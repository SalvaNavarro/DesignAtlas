"""Shared index ownership and production task replication integration tests."""
import json
from pathlib import Path
import sqlite3

import pytest
from sqlalchemy import create_engine, text

from backend.extensions import db
from backend.models import Block, Category, Image, Project, Task, Text, User, UserTask, Visibility
from backend.services.rag.azure_policy import AzurePolicyError
from backend.services.rag.chunking import build_keyword_retrieval_chunks
from backend.services.rag.retrievers import AzureSearchRagRetriever
from backend.services.rag.sync import synchronize_pending_tasks
from devtools.rag_tester import export_task, import_task


@pytest.fixture()
def replica(app, tmp_path):
    db.session.add_all([Category(category_id=1, name='Research'), Visibility(visibility_id=1, name='Design Atlas'),
                        User(user_id=1, name='Sam', surname='Test', portrait='sam.webp'),
                        Project(project_id='P100', name='RAG Project', year=2026),
                        Project(project_id='OTHER', name='Other', year=2026)])
    db.session.flush()
    db.session.add_all([Task(project_id='P100', task_no=4, name='RAG Tester', task_year=2026,
                             category_id=1, visibility_id=1, enable_rag=True),
                        Task(project_id='OTHER', task_no=0, name='Other task', task_year=2026,
                             category_id=1, visibility_id=1, enable_rag=True)])
    db.session.flush()
    db.session.add_all([Block(project_id='P100', task_no=4, block_no=2, block_type='single-text'),
                        UserTask(project_id='P100', task_no=4, user_id=1)])
    db.session.flush()
    db.session.add_all([Text(project_id='P100', task_no=4, block_no=2, text_no=0, content='Moon habitat'),
                        Image(project_id='P100', task_no=4, block_no=2, image_no='a', filename='image.webp', caption='Moon')])
    db.session.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)'))
    db.session.execute(text("INSERT INTO alembic_version VALUES ('test')"))
    db.session.commit()
    source = Path(db.engine.url.database)
    media = Path(app.config['ASSET_ROOT']) / 'P100_RAG_Project' / '004_RAG_Tester'
    media.mkdir(parents=True)
    (media / 'thumbnail.webp').write_bytes(b'thumbnail')
    (media / 'image.webp').write_bytes(b'image')
    destination = tmp_path / 'destination.sqlite3'
    engine = create_engine('sqlite:///' + str(destination))
    db.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)'))
        connection.execute(text("INSERT INTO alembic_version VALUES ('test')"))
    engine.dispose()
    bundle = tmp_path / 'task.zip'
    assets = tmp_path / 'destination-assets'
    state = tmp_path / 'destination-logs' / 'rag-tester.json'
    export_task(source, Path(app.config['ASSET_ROOT']), 'P100', 4, bundle)
    return dict(source=source, database=destination, assets=assets, state_path=state, bundle=bundle)


def copy(replica):
    return import_task(**{k: v for k, v in replica.items() if k != 'source'}, environment='development')


def test_copy_preserves_identity_media_and_replaces_only_owned_task(replica):
    backup = copy(replica)
    assert (backup / 'database.sqlite3').is_file()
    media = replica['assets'] / 'P100_RAG_Project/004_RAG_Tester'
    assert (media / 'thumbnail.webp').read_bytes() == b'thumbnail'
    assert (media / 'image.webp').read_bytes() == b'image'
    with sqlite3.connect(replica['database']) as destination:
        assert destination.execute('SELECT project_id, task_no, block_no, text_no, content FROM text').fetchall() == [('P100', 4, 2, 0, 'Moon habitat')]
        assert destination.execute('SELECT * FROM rag_refresh_marker').fetchall() == []
        destination.execute("UPDATE text SET content='Local edit'")
        destination.execute("INSERT INTO project(project_id, name, year, confidential) VALUES ('LOCAL', 'Unrelated', 2026, 0)")
    (media / 'local-only.webp').write_bytes(b'local')
    copy(replica)
    with sqlite3.connect(replica['database']) as destination:
        assert destination.execute('SELECT content FROM text').fetchone()[0] == 'Moon habitat'
        assert destination.execute("SELECT name FROM project WHERE project_id='LOCAL'").fetchone()[0] == 'Unrelated'
    assert not (media / 'local-only.webp').exists()


def test_unowned_project_collision_is_rejected(replica):
    with sqlite3.connect(replica['database']) as destination:
        destination.execute("INSERT INTO project(project_id, name, year, confidential) VALUES ('P100', 'Unrelated', 2026, 0)")
    with pytest.raises(ValueError, match='collides'):
        copy(replica)
    assert not replica['state_path'].exists()
    with sqlite3.connect(replica['database']) as destination:
        assert destination.execute('SELECT name FROM project').fetchone()[0] == 'Unrelated'


def test_lookup_collision_does_not_overwrite_destination(replica):
    with sqlite3.connect(replica['database']) as destination:
        destination.execute("INSERT INTO category VALUES (1, 'Unrelated')")
    with pytest.raises(ValueError, match='Conflicting category'):
        copy(replica)
    with sqlite3.connect(replica['database']) as destination:
        assert destination.execute('SELECT name FROM category').fetchone()[0] == 'Unrelated'
        assert destination.execute('SELECT * FROM task').fetchall() == []


def test_refresh_refuses_active_draft(replica):
    copy(replica)
    with sqlite3.connect(replica['database']) as destination:
        destination.execute("INSERT INTO draft(status,intent,source_project_id,source_task_no,title,payload_json,created_at,updated_at) VALUES ('active','edit_task','P100',4,'Work','{}','2026-01-01','2026-01-01')")
    with pytest.raises(ValueError, match='active destination draft'):
        copy(replica)


def test_failed_media_install_rolls_back_database_and_restores_assets(replica, monkeypatch):
    copy(replica)
    with sqlite3.connect(replica['database']) as destination:
        destination.execute("UPDATE text SET content='Local edit'")
    import devtools.rag_tester as utility
    original = utility.shutil.move
    def fail_install(source, destination):
        if 'rag-tester-backups' not in str(source):
            raise OSError('Simulated filesystem failure')
        return original(source, destination)
    monkeypatch.setattr(utility.shutil, 'copytree', fail_install)
    with pytest.raises(OSError):
        copy(replica)
    with sqlite3.connect(replica['database']) as destination:
        assert destination.execute('SELECT content FROM text').fetchone()[0] == 'Local edit'
    assert (replica['assets'] / 'P100_RAG_Project/004_RAG_Tester/thumbnail.webp').is_file()
    assert not replica['state_path'].with_suffix('.lock').exists()


def test_source_disabled_is_rejected_without_modifying_source(replica, app):
    task = db.session.get(Task, ('P100', 4))
    task.enable_rag = False
    db.session.commit()
    with pytest.raises(ValueError, match='RAG-disabled'):
        export_task(replica['source'], Path(app.config['ASSET_ROOT']), 'P100', 4, replica['bundle'])


def test_production_source_cannot_be_import_destination(replica):
    replica['database'] = replica['source']
    with pytest.raises(ValueError, match='production source'):
        copy(replica)


def test_dev_keyword_searches_all_tasks_while_azure_uses_imported_identity(app, replica, azure_ready):
    copy(replica)
    app.config.update(RAG_ENVIRONMENT='development', RAG_TESTER_STATE_PATH=replica['state_path'])
    chunks = build_keyword_retrieval_chunks()
    assert {(c.project_id, c.task_no) for c in chunks} == {('P100', 4), ('OTHER', 0)}
    class Search:
        def search(self, **kwargs):
            assert kwargs['filter'] == "project_id eq 'P100' and task_no eq 4"
            return []
    assert AzureSearchRagRetriever(Search()).search('Moon') == []


def test_missing_development_scope_blocks_only_azure(app, tmp_path, azure_ready):
    app.config.update(RAG_ENVIRONMENT='development', RAG_TESTER_STATE_PATH=tmp_path / 'absent.json')
    assert build_keyword_retrieval_chunks() == []
    class NoSearch:
        def search(self, **kwargs):
            pytest.fail('Unscoped Azure query was attempted')
    with pytest.raises(AzurePolicyError):
        AzureSearchRagRetriever(NoSearch()).search('Moon')


@pytest.mark.parametrize('environment,enabled', [('local', True), ('development', True), ('production', False)])
def test_non_writer_cannot_sync_or_rebuild(app, environment, enabled):
    from backend.services.rag.ingestion import rebuild_azure_search_index
    app.config.update(RAG_ENVIRONMENT=environment, RAG_INDEX_WRITER_ENABLED=enabled)
    with pytest.raises(AzurePolicyError, match='production RAG worker'):
        synchronize_pending_tasks(reconcile=True)
    with pytest.raises(AzurePolicyError, match='production RAG worker'):
        rebuild_azure_search_index()


def test_idle_nightly_pass_never_constructs_azure_client(app, monkeypatch):
    def fail():
        pytest.fail('Idle run contacted Azure')
    monkeypatch.setattr('backend.services.rag.sync.build_search_client', fail)
    assert synchronize_pending_tasks() == {'synchronized': 0, 'failed': 0}


def test_imported_task_rename_replaces_old_media_path(replica, app):
    copy(replica)
    task = db.session.get(Task, ('P100', 4))
    task.name = 'Renamed Tester'
    db.session.commit()
    source_assets = Path(app.config['ASSET_ROOT'])
    (source_assets / 'P100_RAG_Project/004_RAG_Tester').rename(source_assets / 'P100_RAG_Project/004_Renamed_Tester')
    export_task(replica['source'], source_assets, 'P100', 4, replica['bundle'])
    copy(replica)
    assert not (replica['assets'] / 'P100_RAG_Project/004_RAG_Tester').exists()
    assert (replica['assets'] / 'P100_RAG_Project/004_Renamed_Tester/thumbnail.webp').is_file()


def test_archive_cannot_write_outside_task_assets(replica):
    import zipfile
    with zipfile.ZipFile(replica['bundle'], 'a') as archive:
        archive.writestr('assets/../../outside.txt', b'bad')
    with pytest.raises(ValueError, match='Unsafe media path'):
        copy(replica)
    assert not replica['state_path'].exists()
    assert not (replica['assets'].parent / 'outside.txt').exists()


def test_schema_mismatch_refuses_import(replica):
    with sqlite3.connect(replica['database']) as destination:
        destination.execute("UPDATE alembic_version SET version_num='different'")
    with pytest.raises(ValueError, match='Migration revisions differ'):
        copy(replica)


def test_import_lock_blocks_development_retrieval(app, replica):
    copy(replica)
    app.config.update(RAG_ENVIRONMENT='development', RAG_TESTER_STATE_PATH=replica['state_path'])
    replica['state_path'].with_suffix('.lock').touch()
    with pytest.raises(AzurePolicyError):
        build_keyword_retrieval_chunks()


def test_failed_rollback_keeps_lock_and_recovery_snapshot(replica, monkeypatch):
    copy(replica)
    from devtools.rag_tester import RecoveryRequired
    def fail_move(*args, **kwargs):
        raise OSError('Cannot install or restore media')
    monkeypatch.setattr('devtools.rag_tester.shutil.move', fail_move)
    monkeypatch.setattr('devtools.rag_tester.shutil.copytree', fail_move)
    with pytest.raises(RecoveryRequired, match='before removing the import lock'):
        copy(replica)
    assert replica['state_path'].with_suffix('.lock').exists()
    snapshots = replica['state_path'].parent / 'rag-tester-backups'
    assert any(snapshots.glob('*/assets/thumbnail.webp'))


@pytest.mark.parametrize('environment', ['local', 'development'])
def test_keyword_supplements_azure_with_lunar_content_outside_tester(app, replica, azure_ready, environment):
    from backend.services.rag.service import answer_question

    copy(replica)
    app.config.update(RAG_ENVIRONMENT=environment, RAG_TESTER_STATE_PATH=replica['state_path'],
                      RAG_BACKEND='azure_search', RAG_AZURE_ENABLED=True)
    other = db.session.get(Task, ('OTHER', 0))
    other.enable_rag = False
    db.session.add(Block(project_id='OTHER', task_no=0, block_no=1, block_type='single-text'))
    db.session.flush()
    db.session.add(Text(project_id='OTHER', task_no=0, block_no=1, text_no=0, content='Lunar habitat research'))
    db.session.commit()

    class Search:
        def search(self, **kwargs):
            assert kwargs['filter'] == "project_id eq 'P100' and task_no eq 4"
            return []

    result = answer_question('lunar', retriever=AzureSearchRagRetriever(Search()))
    assert [(item.project_id, item.task_no, item.source) for item in result.citations] == [('OTHER', 0, 'keyword')]
    assert result.retrieval.keyword == 'success'
