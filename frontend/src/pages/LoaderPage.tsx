import { LoaderThumbnailPreview } from '../components/LoaderThumbnailPreview'
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  LOADER_PASSWORD_STORAGE_KEY,
  LOADER_PREVIEW_STORAGE_KEY,
  deleteLoaderTask,
  discardLoaderDraft,
  fetchLoaderDrafts,
  fetchLoaderOptions,
  fetchLoaderTasks,
  openLoaderEditDraft,
  publishLoaderDraft,
  saveLoaderDraft,
  submitLoaderDraftPreview,
} from '../api/loader'
import { Header } from '../components/Header'
import {
  BLOCK_TYPES,
  INITIAL_LOADER_FORM,
  addLoaderBlock,
  addLoaderPerson,
  applyLoaderOptionDefaults,
  hydrateLoaderDraftPayload,
  moveLoaderBlock,
  removeLoaderBlock,
  removeLoaderPerson,
  replaceLoaderBlock,
  updateLoaderField,
  validateLoaderForm,
} from '../loaderForm'
import { navigateTo } from '../navigation'
import type {
  LoaderDraft,
  LoaderBlockType,
  LoaderContentBlock,
  LoaderContentType,
  LoaderFormState,
  LoaderMediaItem,
  LoaderOptions,
  LoaderTaskOption,
  LoaderUserOption,
} from '../types/loader'
import './LoaderPage.css'

type LoadingState = 'idle' | 'loading' | 'loaded' | 'error'
type SubmitState = 'idle' | 'previewing' | 'submitting'
type DraftSaveState = 'idle' | 'saving'
type DraftDiscardState = 'idle' | 'discarding'
type TaskDeleteState = 'idle' | 'deleting'
type LoaderMode = 'entry' | 'form' | 'drafts' | 'tasks'

export function LoaderPage() {
  const [passwordInput, setPasswordInput] = useState('')
  const [password, setPassword] = useState(() => sessionStorage.getItem(LOADER_PASSWORD_STORAGE_KEY) ?? '')
  const [options, setOptions] = useState<LoaderOptions | null>(null)
  const [form, setForm] = useState<LoaderFormState>(INITIAL_LOADER_FORM)
  const [status, setStatus] = useState<LoadingState>('idle')
  const [submitStatus, setSubmitStatus] = useState<SubmitState>('idle')
  const [loaderMode, setLoaderMode] = useState<LoaderMode>('entry')
  const [drafts, setDrafts] = useState<LoaderDraft[]>([])
  const [draftsStatus, setDraftsStatus] = useState<LoadingState>('idle')
  const [taskOptions, setTaskOptions] = useState<LoaderTaskOption[]>([])
  const [taskOptionsStatus, setTaskOptionsStatus] = useState<LoadingState>('idle')
  const [activeDraft, setActiveDraft] = useState<LoaderDraft | null>(null)
  const [lastSavedSignature, setLastSavedSignature] = useState(() => draftFormSignature(INITIAL_LOADER_FORM))
  const [draftSaveStatus, setDraftSaveStatus] = useState<DraftSaveState>('idle')
  const [draftDiscardStatus, setDraftDiscardStatus] = useState<DraftDiscardState>('idle')
  const [taskDeleteStatus, setTaskDeleteStatus] = useState<TaskDeleteState>('idle')
  const [taskDeleteCandidate, setTaskDeleteCandidate] = useState<LoaderTaskOption | null>(null)
  const [taskDeleteConfirmation, setTaskDeleteConfirmation] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const [addBlockType, setAddBlockType] = useState<LoaderBlockType>('single-text')
  const [personSearch, setPersonSearch] = useState('')
  const [taskSearch, setTaskSearch] = useState('')

  const loadOptions = useCallback(async (nextPassword: string, signal?: AbortSignal) => {
    setStatus('loading')
    setMessage(null)

    try {
      const nextOptions = await fetchLoaderOptions(nextPassword, signal)
      setOptions(nextOptions)
      setForm((current) => applyLoaderOptionDefaults(current, nextOptions))
      setLoaderMode('entry')
      setStatus('loaded')
      sessionStorage.setItem(LOADER_PASSWORD_STORAGE_KEY, nextPassword)
      setPassword(nextPassword)
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        return
      }

      sessionStorage.removeItem(LOADER_PASSWORD_STORAGE_KEY)
      setPassword('')
      setStatus('error')
      setMessage(error instanceof Error ? error.message : 'Could not load loader options.')
    }
  }, [])

  useEffect(() => {
    if (!password) {
      return undefined
    }

    const controller = new AbortController()
    void loadOptions(password, controller.signal)
    return () => controller.abort()
  }, [loadOptions, password])

  const selectedUsers = useMemo(() => {
    if (!options) {
      return []
    }

    return form.selectedPeople
      .map((userId) => options.users.find((user) => user.userId === userId))
      .filter((user): user is LoaderUserOption => Boolean(user))
  }, [form.selectedPeople, options])

  const currentSignature = useMemo(() => draftFormSignature(form), [form])
  const hasUnsavedChanges = loaderMode === 'form' && currentSignature !== lastSavedSignature
  const isDiscardingDraft = draftDiscardStatus === 'discarding'

  useEffect(() => {
    if (!hasUnsavedChanges) {
      return undefined
    }

    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }

    window.addEventListener('beforeunload', handleBeforeUnload)
    return () => window.removeEventListener('beforeunload', handleBeforeUnload)
  }, [hasUnsavedChanges])

  const filteredUsers = useMemo(() => {
    if (!options) {
      return []
    }

    const query = personSearch.trim().toLowerCase()
    return options.users
      .filter((user) => !form.selectedPeople.includes(user.userId))
      .filter((user) => userLabel(user).toLowerCase().includes(query))
  }, [form.selectedPeople, options, personSearch])

  const handlePasswordSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const nextPassword = passwordInput.trim()

    if (!nextPassword) {
      setMessage('Enter the loader password.')
      return
    }

    void loadOptions(nextPassword)
  }

  const updateField = <Key extends keyof LoaderFormState>(key: Key, value: LoaderFormState[Key]) => {
    setForm((current) => updateLoaderField(current, key, value))
  }

  const addBlock = () => {
    setForm((current) => addLoaderBlock(current, addBlockType))
  }

  const removeBlock = (blockId: string) => {
    setForm((current) => removeLoaderBlock(current, blockId))
  }

  const moveBlock = (blockId: string, direction: -1 | 1) => {
    setForm((current) => moveLoaderBlock(current, blockId, direction))
  }

  const updateBlock = (blockId: string, nextBlock: LoaderContentBlock) => {
    setForm((current) => replaceLoaderBlock(current, blockId, nextBlock))
  }

  const addPerson = (userId: number) => {
    setForm((current) => addLoaderPerson(current, userId))
    setPersonSearch('')
  }

  const removePerson = (userId: number) => {
    setForm((current) => removeLoaderPerson(current, userId))
  }


  const confirmDiscardChanges = () => {
    return !hasUnsavedChanges || window.confirm('You have unsaved changes. Leave without saving?')
  }

  const resetDraftTracking = (nextForm: LoaderFormState, nextDraft: LoaderDraft | null = null) => {
    setActiveDraft(nextDraft)
    setLastSavedSignature(draftFormSignature(nextForm))
  }

  const createFreshForm = useCallback(() => {
    return options
      ? applyLoaderOptionDefaults({ ...INITIAL_LOADER_FORM, blocks: [], selectedPeople: [], thumbnail: null, draftThumbnail: undefined, productionThumbnail: undefined }, options)
      : INITIAL_LOADER_FORM
  }, [options])

  const saveDraft = async () => {
    if (!password || !options || draftSaveStatus === 'saving' || isDiscardingDraft) {
      return null
    }

    setDraftSaveStatus('saving')
    setMessage(null)

    try {
      const savedDraft = await saveLoaderDraft(form, password, activeDraft?.draftId, activeDraft?.intent ?? 'create_task')
      const hydratedForm = hydrateLoaderDraftPayload(savedDraft.payload, options)
      setForm(hydratedForm)
      setActiveDraft(savedDraft)
      setLastSavedSignature(draftFormSignature(hydratedForm))
      return savedDraft
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not save draft.')
      return null
    } finally {
      setDraftSaveStatus('idle')
    }
  }

  const lockLoader = () => {
    if (!confirmDiscardChanges()) {
      return
    }

    sessionStorage.removeItem(LOADER_PASSWORD_STORAGE_KEY)
    setPassword('')
    setOptions(null)
    setStatus('idle')
    setLoaderMode('entry')
    setDrafts([])
    setDraftsStatus('idle')
    setTaskOptions([])
    setTaskOptionsStatus('idle')
    setActiveDraft(null)
    setLastSavedSignature(draftFormSignature(INITIAL_LOADER_FORM))
  }

  const startCreateNew = () => {
    if (!confirmDiscardChanges()) {
      return
    }

    if (!options) {
      return
    }

    const nextForm = createFreshForm()
    setForm(nextForm)
    resetDraftTracking(nextForm)
    setMessage(null)
    setLoaderMode('form')
  }

  const openDraftList = async () => {
    if (!confirmDiscardChanges()) {
      return
    }

    if (!password || draftsStatus === 'loading') {
      return
    }

    setLoaderMode('drafts')
    setDraftsStatus('loading')
    setMessage(null)

    try {
      const nextDrafts = await fetchLoaderDrafts(password)
      setDrafts(nextDrafts)
      setDraftsStatus('loaded')
    } catch (error) {
      setDraftsStatus('error')
      setMessage(error instanceof Error ? error.message : 'Could not load drafts.')
    }
  }

  const openTaskPicker = async () => {
    if (!confirmDiscardChanges()) {
      return
    }

    if (!password || taskOptionsStatus === 'loading') {
      return
    }

    setLoaderMode('tasks')
    setTaskOptionsStatus('loading')
    setMessage(null)

    try {
      const nextTasks = await fetchLoaderTasks(password, taskSearch)
      setTaskOptions(nextTasks)
      setTaskOptionsStatus('loaded')
    } catch (error) {
      setTaskOptionsStatus('error')
      setMessage(error instanceof Error ? error.message : 'Could not load production tasks.')
    }
  }

  const selectTaskForEdit = async (task: LoaderTaskOption) => {
    if (!options || !password) {
      return
    }

    setTaskOptionsStatus('loading')
    setMessage(null)

    try {
      const draft = await openLoaderEditDraft(task, password)
      openDraft(draft)
    } catch (error) {
      setTaskOptionsStatus('error')
      setMessage(error instanceof Error ? error.message : 'Could not open edit draft.')
    }
  }

  const openTaskDeleteDialog = (task: LoaderTaskOption) => {
    setTaskDeleteCandidate(task)
    setTaskDeleteConfirmation('')
    setMessage(null)
  }

  const closeTaskDeleteDialog = () => {
    if (taskDeleteStatus === 'deleting') {
      return
    }

    setTaskDeleteCandidate(null)
    setTaskDeleteConfirmation('')
  }

  const confirmTaskDelete = async () => {
    if (!password || !taskDeleteCandidate || taskDeleteConfirmation !== taskDeleteCandidate.taskName || taskDeleteStatus !== 'idle') {
      return
    }

    setTaskDeleteStatus('deleting')
    setMessage(null)

    try {
      await deleteLoaderTask(taskDeleteCandidate, password, taskDeleteConfirmation)
      setTaskOptions((current) => current.filter((task) => task.projectId !== taskDeleteCandidate.projectId || task.taskNo !== taskDeleteCandidate.taskNo))
      setTaskDeleteCandidate(null)
      setTaskDeleteConfirmation('')
      setMessage('Task deleted.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not delete task.')
    } finally {
      setTaskDeleteStatus('idle')
    }
  }

  const openDraft = (draft: LoaderDraft) => {
    if (!options) {
      return
    }

    const nextForm = hydrateLoaderDraftPayload(draft.payload, options)
    setForm(nextForm)
    resetDraftTracking(nextForm, draft)
    setMessage(null)
    setLoaderMode('form')
  }

  const discardActiveDraft = async () => {
    if (!password || !options || !activeDraft || isDiscardingDraft) {
      return
    }

    if (!window.confirm('Discard this draft? This cannot be undone.')) {
      return
    }

    setDraftDiscardStatus('discarding')
    setMessage(null)

    try {
      await discardLoaderDraft(activeDraft.draftId, password)
      const nextForm = createFreshForm()
      setForm(nextForm)
      resetDraftTracking(nextForm)
      setDrafts((current) => current.filter((draft) => draft.draftId !== activeDraft.draftId))
      setLoaderMode('entry')
      setMessage('Draft discarded.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not discard draft.')
    } finally {
      setDraftDiscardStatus('idle')
    }
  }

  const handlePreview = async () => {
    if (!password || !options || submitStatus !== 'idle' || isDiscardingDraft) {
      return
    }

    const validationError = validateLoaderForm(form, options, true)
    if (validationError) {
      setMessage(validationError)
      return
    }

    setSubmitStatus('previewing')
    setMessage(null)

    const savedDraft = await saveDraft()
    if (!savedDraft) {
      setSubmitStatus('idle')
      return
    }

    const previewWindow = window.open('', '_blank')

    try {
      const previewResult = await submitLoaderDraftPreview(savedDraft.draftId, password)
      const previewPayload = JSON.stringify(previewResult.payload)
      const previewStorage = previewWindow?.sessionStorage ?? sessionStorage
      previewStorage.setItem(LOADER_PREVIEW_STORAGE_KEY, previewPayload)
      previewWindow?.location.assign('/preview')
    } catch (error) {
      previewWindow?.close()
      setMessage(error instanceof Error ? error.message : 'Could not generate preview.')
    } finally {
      setSubmitStatus('idle')
    }
  }

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (!password || !options || submitStatus !== 'idle' || isDiscardingDraft) {
      return
    }

    const validationError = validateLoaderForm(form, options, false)
    if (validationError) {
      setMessage(validationError)
      return
    }

    setSubmitStatus('submitting')
    setMessage(null)

    const savedDraft = await saveDraft()
    if (!savedDraft) {
      setSubmitStatus('idle')
      return
    }

    try {
      const result = await publishLoaderDraft(savedDraft.draftId, password)
      navigateTo(`/tasks/${encodeURIComponent(result.projectId)}/${result.taskNo}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not publish draft.')
    } finally {
      setSubmitStatus('idle')
    }
  }

  if (!password || status === 'error') {
    return (
      <main className="loader-page loader-page--gate">
        <Header />
        <form className="loader-gate" onSubmit={handlePasswordSubmit}>
          <h1>Content loader</h1>
          <label htmlFor="loader-password">Password</label>
          <input
            id="loader-password"
            type="password"
            value={passwordInput}
            onChange={(event) => setPasswordInput(event.target.value)}
            autoComplete="current-password"
          />
          {message ? <p className="loader-message loader-message--error">{message}</p> : null}
          <button type="submit">Unlock loader</button>
        </form>
      </main>
    )
  }

  if (status === 'loading' || !options) {
    return (
      <main className="loader-page">
        <Header />
        <section className="loader-state" aria-live="polite">
          <p>Loading loader options...</p>
        </section>
      </main>
    )
  }


  if (loaderMode === 'entry') {
    return (
      <main className="loader-page">
        <Header
          actions={
            <button type="button" className="loader-page__secondary-button" onClick={lockLoader}>
              Lock
            </button>
          }
          title="Content loader"
        />

        <section className="loader-entry" aria-labelledby="loader-entry-title">
          <h1 id="loader-entry-title">What do you want to do?</h1>
          {message ? <p className="loader-message">{message}</p> : null}
          <div className="loader-entry__choices">
            <button type="button" onClick={startCreateNew}>
              <span>Create new</span>
              <small>Start a new draftable loader form.</small>
            </button>
            <button type="button" onClick={() => void openTaskPicker()}>
              <span>Edit existing</span>
              <small>Search production tasks and open an edit draft.</small>
            </button>
            <button type="button" onClick={() => void openDraftList()}>
              <span>Open draft</span>
              <small>Continue an active saved draft.</small>
            </button>
          </div>
        </section>
      </main>
    )
  }

  if (loaderMode === 'tasks') {
    return (
      <main className="loader-page">
        <Header
          actions={
            <button type="button" className="loader-page__secondary-button" onClick={lockLoader}>
              Lock
            </button>
          }
          title="Content loader"
        />

        <section className="loader-drafts" aria-labelledby="loader-tasks-title">
          <div className="loader-panel__heading">
            <h1 id="loader-tasks-title">Edit existing</h1>
            <button type="button" className="loader-page__secondary-button" onClick={() => setLoaderMode('entry')}>
              Back
            </button>
          </div>

          <form className="loader-search" onSubmit={(event) => { event.preventDefault(); void openTaskPicker() }}>
            <label htmlFor="loader-task-search">Search production tasks</label>
            <div className="loader-search__row">
              <input
                id="loader-task-search"
                type="search"
                value={taskSearch}
                onChange={(event) => setTaskSearch(event.target.value)}
                placeholder="Project, task, or year"
              />
              <button type="submit" disabled={taskOptionsStatus === 'loading'}>
                Search
              </button>
            </div>
          </form>

          {taskOptionsStatus === 'loading' ? <p className="loader-empty">Loading production tasks...</p> : null}
          {taskOptionsStatus === 'error' && message ? <p className="loader-message loader-message--error">{message}</p> : null}
          {taskOptionsStatus !== 'error' && message ? <p className="loader-message">{message}</p> : null}
          {taskOptionsStatus === 'loaded' && taskOptions.length === 0 ? <p className="loader-empty">No production tasks found.</p> : null}

          {taskOptions.length > 0 ? (
            <div className="loader-draft-list">
              {taskOptions.map((task) => (
                <div className="loader-task-row" key={`${task.projectId}-${task.taskNo}`}>
                  <button className="loader-draft-row loader-task-row__open" type="button" onClick={() => void selectTaskForEdit(task)}>
                    <span className="loader-task-row__thumbnail" aria-hidden="true">
                      {task.thumbnailUrl ? <img src={task.thumbnailUrl} alt="" loading="lazy" /> : null}
                    </span>
                    <span>
                      <strong>{task.taskName}</strong>
                      <small>{task.projectId} - {task.projectName}</small>
                    </span>
                    <span>
                      <small>Task {task.taskNo}</small>
                      <time>{task.taskYear}</time>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="loader-task-row__delete"
                    aria-label={`Delete ${task.taskName}`}
                    title="Delete task"
                    onClick={() => openTaskDeleteDialog(task)}
                  >
                    <TrashIcon />
                  </button>
                </div>
              ))}
            </div>
          ) : null}
        </section>

        {taskDeleteCandidate ? (
          <div className="loader-modal-backdrop" role="presentation">
            <section className="loader-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="loader-delete-title">
              <h2 id="loader-delete-title">Delete task</h2>
              <p>Are you sure you want to delete this task? It will be hidden from the site and editing tools. Restoration requires an administrator.</p>
              <dl>
                <div>
                  <dt>Task</dt>
                  <dd>{taskDeleteCandidate.taskName}</dd>
                </div>
                <div>
                  <dt>Reference</dt>
                  <dd>{taskDeleteCandidate.projectId} / Task {taskDeleteCandidate.taskNo}</dd>
                </div>
              </dl>
              <label htmlFor="loader-delete-confirmation">Type the task name to confirm</label>
              <input
                id="loader-delete-confirmation"
                value={taskDeleteConfirmation}
                onChange={(event) => setTaskDeleteConfirmation(event.target.value)}
                disabled={taskDeleteStatus === 'deleting'}
              />
              <div className="loader-delete-dialog__actions">
                <button type="button" className="loader-page__secondary-button" onClick={closeTaskDeleteDialog} disabled={taskDeleteStatus === 'deleting'}>
                  Cancel
                </button>
                <button
                  type="button"
                  className="loader-page__danger-button"
                  onClick={() => void confirmTaskDelete()}
                  disabled={taskDeleteConfirmation !== taskDeleteCandidate.taskName || taskDeleteStatus === 'deleting'}
                >
                  {taskDeleteStatus === 'deleting' ? 'Deleting...' : 'Delete task'}
                </button>
              </div>
            </section>
          </div>
        ) : null}
      </main>
    )
  }

  if (loaderMode === 'drafts') {
    return (
      <main className="loader-page">
        <Header
          actions={
            <button type="button" className="loader-page__secondary-button" onClick={lockLoader}>
              Lock
            </button>
          }
          title="Content loader"
        />

        <section className="loader-drafts" aria-labelledby="loader-drafts-title">
          <div className="loader-panel__heading">
            <h1 id="loader-drafts-title">Open draft</h1>
            <button type="button" className="loader-page__secondary-button" onClick={() => setLoaderMode('entry')}>
              Back
            </button>
          </div>

          {draftsStatus === 'loading' ? <p className="loader-empty">Loading drafts...</p> : null}
          {draftsStatus === 'error' && message ? <p className="loader-message loader-message--error">{message}</p> : null}
          {draftsStatus === 'loaded' && drafts.length === 0 ? <p className="loader-empty">No active drafts found.</p> : null}

          {drafts.length > 0 ? (
            <div className="loader-draft-list">
              {drafts.map((draft) => (
                <button className="loader-draft-row" key={draft.draftId} type="button" onClick={() => openDraft(draft)}>
                  <span>
                    <strong>{draft.title}</strong>
                    <small>{formatDraftIntent(draft.intent)} - {draftSourceContext(draft)}</small>
                  </span>
                  <span>
                    <small>{draft.status}</small>
                    <time dateTime={draft.updatedAt}>{formatDraftDate(draft.updatedAt)}</time>
                  </span>
                </button>
              ))}
            </div>
          ) : null}
        </section>
      </main>
    )
  }


  const isEditDraft = activeDraft?.intent === 'edit_task'

  return (
    <main className="loader-page">
      <Header
        actions={
          <div className="loader-header-actions">
            <span className="loader-draft-status">{hasUnsavedChanges ? 'Unsaved changes' : activeDraft ? 'All changes saved' : 'Not saved yet'}</span>
            <button type="button" className="loader-page__secondary-button" onClick={() => void saveDraft()} disabled={draftSaveStatus === 'saving' || isDiscardingDraft}>
              {draftSaveStatus === 'saving' ? 'Saving...' : 'Save draft'}
            </button>
            <button type="button" className="loader-page__secondary-button" onClick={() => void openDraftList()}>
              Open drafts
            </button>
            {activeDraft ? (
              <button
                type="button"
                className="loader-page__secondary-button loader-page__danger-button"
                onClick={() => void discardActiveDraft()}
                disabled={isDiscardingDraft}
              >
                {draftDiscardStatus === 'discarding' ? 'Discarding...' : 'Discard draft'}
              </button>
            ) : null}
            <button type="button" className="loader-page__secondary-button" onClick={lockLoader}>
              Lock
            </button>
          </div>
        }
        title="Content loader"
      />

      <form className="loader-form" onSubmit={handleSubmit}>
        <section className="loader-panel">
          <h2>Project</h2>
          <div className="loader-grid loader-grid--two">
            <label>
              Mode
              <select
                value={form.projectMode}
                onChange={(event) => updateField('projectMode', event.target.value as 'existing' | 'new')}
                disabled={isEditDraft}
              >
                <option value="existing">Existing project</option>
                <option value="new">Add new project</option>
              </select>
            </label>

            {form.projectMode === 'existing' ? (
              <label>
                Project
                <select
                  value={form.projectSelect}
                  onChange={(event) => updateField('projectSelect', event.target.value)}
                  disabled={isEditDraft}
                >
                  {options.projects.map((project) => (
                    <option key={project.projectId} value={project.projectId}>
                      {project.projectId} - {project.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <label>
                Confidential
                <select
                  value={form.projectConfidential ? 'true' : 'false'}
                  onChange={(event) => updateField('projectConfidential', event.target.value === 'true')}
                >
                  <option value="true">Yes</option>
                  <option value="false">No</option>
                </select>
              </label>
            )}
          </div>



          {isEditDraft && form.projectContext ? (
            <div className="loader-readonly-context" aria-label="Project context">
              <span>Project</span>
              <strong>{form.projectContext.projectId} - {form.projectContext.name}</strong>
              {form.projectContext.collaborators ? <small>Collaborators: {form.projectContext.collaborators}</small> : null}
              <small>Confidential: {form.projectContext.confidential ? 'Yes' : 'No'}</small>
              <small>{form.projectContext.year}{form.projectContext.client ? ` - ${form.projectContext.client}` : ''}</small>
            </div>
          ) : null}

          {form.projectMode === 'new' ? (
            <div className="loader-grid loader-grid--two">
              <TextInput label="Project code" value={form.projectCode} onChange={(value) => updateField('projectCode', value)} />
              <TextInput label="Project name" value={form.projectName} onChange={(value) => updateField('projectName', value)} />
              <TextInput label="Project year" type="number" value={form.projectYear} onChange={(value) => updateField('projectYear', value)} />
              <TextInput label="Client" value={form.projectClient} onChange={(value) => updateField('projectClient', value)} />
              <TextInput
                label="Collaborators"
                value={form.projectCollaborators}
                onChange={(value) => updateField('projectCollaborators', value)}
              />
            </div>
          ) : null}
        </section>

        <section className="loader-panel">
          <h2>Task</h2>
          <div className="loader-grid loader-grid--two">
            <TextInput label="Task name" value={form.taskName} onChange={(value) => updateField('taskName', value)} />
            <TextInput label="Task year" type="number" value={form.taskYear} onChange={(value) => updateField('taskYear', value)} />
            <label>
              Visibility
              <select value={form.visibilityId} onChange={(event) => updateField('visibilityId', event.target.value)}>
                {options.visibility.map((visibility) => (
                  <option key={visibility.visibilityId} value={visibility.visibilityId}>
                    {visibility.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Category
              <select value={form.categoryId} onChange={(event) => updateField('categoryId', event.target.value)}>
                {options.categories.map((category) => (
                  <option key={category.categoryId} value={category.categoryId}>
                    {category.name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="loader-grid loader-grid--two">
            <div>
              <label>
                Thumbnail
                <input
                  type="file"
                  accept="image/*,.mp4,.mov,.webm"
                  disabled={draftSaveStatus === 'saving' || submitStatus !== 'idle'}
                  aria-describedby="thumbnail-help"
                  onChange={(event) => {
                    const file = event.target.files?.[0]
                    // Keep the File in form state, not in the native picker, so
                    // choosing the same path again always emits a change event.
                    event.target.value = ''
                    if (!file) return
                    const video = /\.(mp4|mov|webm)$/i.test(file.name)
                    if ((!file.type.startsWith('image/') && !video) || (video && file.size > 100 * 1024 * 1024)) {
                      setMessage('Choose an image or an MP4, MOV, or WebM video of 100 MB or smaller.')
                      event.target.value = ''
                      return
                    }
                    setMessage(null)
                    setForm((current) => ({ ...current, thumbnail: file }))
                  }}
                />
              </label>
              <p id="thumbnail-help">Options: Image, GIF or video (Videos should not be longer than 20 seconds. MP4, MOV, or WebM; max size 100 MB)</p>
              {form.thumbnail ? <p role="status">{draftSaveStatus === 'saving' && /\.(mp4|mov|webm)$/i.test(form.thumbnail.name)
                ? 'Optimizing video...' : `Selected: ${form.thumbnail.name}. Save draft to prepare and preview the new thumbnail.`}</p> : null}
              <LoaderThumbnailPreview draft={form.draftThumbnail} production={form.productionThumbnail} password={password} />
              {form.draftThumbnail ? <p className="loader-media-input__saved">Saved: {form.draftThumbnail.originalFilename}</p> : null}
              {form.productionThumbnail ? <p className="loader-media-input__saved">Existing: {form.productionThumbnail.filename}</p> : null}
            </div>
            <label>
              Content type
              <select
                value={form.contentType}
                onChange={(event) => updateField('contentType', event.target.value as LoaderContentType)}
              >
                <option value="upload_new">Upload new content</option>
                <option value="link_page">Link to existing web page</option>
              </select>
            </label>
          </div>

          <label className="loader-checkbox">
            <input
              type="checkbox"
              checked={form.enableRag}
              onChange={(event) => updateField('enableRag', event.target.checked)}
            />
            <span>Add to RAG</span>
          </label>
          <div className="loader-team">
            <label htmlFor="person-search">Team members</label>
            <input
              id="person-search"
              type="search"
              value={personSearch}
              onChange={(event) => setPersonSearch(event.target.value)}
              placeholder="Search people"
            />
            {filteredUsers.length > 0 ? (
              <div className="loader-team__results">
                {filteredUsers.map((user) => (
                  <button key={user.userId} type="button" onClick={() => addPerson(user.userId)}>
                    {userLabel(user)}
                  </button>
                ))}
              </div>
            ) : null}
            {selectedUsers.length > 0 ? (
              <div className="loader-team__selected-group">
                <p>Selected members</p>
                <div className="loader-team__selected">
                  {selectedUsers.map((user) => (
                    <button
                      aria-label={`Remove ${userLabel(user)}`}
                      className="loader-team__selected-member"
                      key={user.userId}
                      type="button"
                      onClick={() => removePerson(user.userId)}
                    >
                      <span>{userLabel(user)}</span>
                      <span aria-hidden="true" className="loader-team__remove-mark">
                        x
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </div>

          {form.contentType === 'link_page' ? (
            <TextInput
              label="External link"
              value={form.externalLink}
              onChange={(value) => updateField('externalLink', value)}
            />
          ) : null}
        </section>

        {form.contentType === 'upload_new' ? (
          <section className="loader-panel">
            <div className="loader-panel__heading">
              <h2>Content blocks</h2>
              <div className="loader-add-block">
                <select
                  aria-label="Content blocks"
                  value={addBlockType}
                  onChange={(event) => setAddBlockType(event.target.value as LoaderBlockType)}
                >
                  {BLOCK_TYPES.map((blockType) => (
                    <option key={blockType.value} value={blockType.value}>
                      {blockType.label}
                    </option>
                  ))}
                </select>
                <button type="button" onClick={addBlock}>
                  Add block
                </button>
              </div>
            </div>

            <div className="loader-block-list">
              {form.blocks.map((block, index) => (
                <BlockEditor
                  block={block}
                  index={index}
                  isFirst={index === 0}
                  isLast={index === form.blocks.length - 1}
                  key={block.id}
                  onChange={(nextBlock) => updateBlock(block.id, nextBlock)}
                  onMove={(direction) => moveBlock(block.id, direction)}
                  onRemove={() => removeBlock(block.id)}
                />
              ))}
              {form.blocks.length === 0 ? <p className="loader-empty">No blocks added yet.</p> : null}
            </div>
          </section>
        ) : null}

        {message ? <p className="loader-message loader-message--error">{message}</p> : null}

        <div className="loader-actions">
          <button type="button" onClick={() => void handlePreview()} disabled={submitStatus !== 'idle' || isDiscardingDraft}>
            {submitStatus === 'previewing' ? 'Previewing...' : 'Preview'}
          </button>
          <button type="submit" disabled={submitStatus !== 'idle' || isDiscardingDraft}>
            {submitStatus === 'submitting' ? 'Publishing...' : 'Publish task'}
          </button>
        </div>
      </form>
    </main>
  )
}

function BlockEditor({
  block,
  index,
  isFirst,
  isLast,
  onChange,
  onMove,
  onRemove,
}: {
  block: LoaderContentBlock
  index: number
  isFirst: boolean
  isLast: boolean
  onChange: (block: LoaderContentBlock) => void
  onMove: (direction: -1 | 1) => void
  onRemove: () => void
}) {
  const label = BLOCK_TYPES.find((blockType) => blockType.value === block.type)?.label ?? block.type

  const updateText = (textIndex: number, value: string) => {
    const texts = [...block.texts]
    texts[textIndex] = value
    onChange({ ...block, texts })
  }

  const updateImage = (imageIndex: number, image: LoaderMediaItem) => {
    const images = [...block.images]
    images[imageIndex] = image
    onChange({ ...block, images })
  }

  const updateVideo = (videoIndex: number, video: LoaderMediaItem) => {
    const videos = [...block.videos]
    videos[videoIndex] = video
    onChange({ ...block, videos })
  }

  return (
    <article className="loader-block">
      <div className="loader-block__header">
        <h3>
          Block {index + 1}: {label}
        </h3>
        <div className="loader-block__controls">
          <button type="button" onClick={() => onMove(-1)} disabled={isFirst}>
            Up
          </button>
          <button type="button" onClick={() => onMove(1)} disabled={isLast}>
            Down
          </button>
          <button type="button" onClick={onRemove}>
            Remove
          </button>
        </div>
      </div>

      {block.texts.map((text, textIndex) => (
        <label key={`${block.id}-text-${textIndex}`}>
          Text {textIndex + 1}
          <textarea value={text} rows={6} onChange={(event) => updateText(textIndex, event.target.value)} />
        </label>
      ))}

      {block.images.map((image, imageIndex) => (
        <MediaInput
          accept="image/*"
          item={image}
          key={image.id}
          label={`Image ${imageIndex + 1}`}
          onChange={(nextImage) => updateImage(imageIndex, nextImage)}
        />
      ))}

      {block.videos.map((video, videoIndex) => (
        <MediaInput
          accept="video/*"
          item={video}
          key={video.id}
          label={`Video ${videoIndex + 1}`}
          onChange={(nextVideo) => updateVideo(videoIndex, nextVideo)}
        />
      ))}
    </article>
  )
}

function MediaInput({
  accept,
  item,
  label,
  onChange,
}: {
  accept: string
  item: LoaderMediaItem
  label: string
  onChange: (item: LoaderMediaItem) => void
}) {
  return (
    <div className="loader-media-input">
      <label>
        {label}
        <input
          type="file"
          accept={accept}
          onChange={(event) => onChange({ ...item, file: event.target.files?.[0] ?? null, draftMedia: undefined, productionMedia: undefined })}
        />
      </label>
      {item.draftMedia ? <p className="loader-media-input__saved">Saved: {item.draftMedia.originalFilename}</p> : null}
      {item.productionMedia ? <p className="loader-media-input__saved">Existing: {item.productionMedia.filename}</p> : null}
      <TextInput label={`${label} caption`} value={item.caption} onChange={(caption) => onChange({ ...item, caption })} />
    </div>
  )
}



function draftFormSignature(form: LoaderFormState) {
  return JSON.stringify({
    ...form,
    thumbnail: fileSignature(form.thumbnail),
    draftThumbnailId: form.draftThumbnail?.draftMediaId ?? null,
    productionThumbnail: form.productionThumbnail?.filename ?? null,
    blocks: form.blocks.map((block) => ({
      ...block,
      images: block.images.map(mediaSignature),
      videos: block.videos.map(mediaSignature),
    })),
  })
}

function mediaSignature(item: LoaderMediaItem) {
  return {
    id: item.id,
    caption: item.caption,
    draftMediaId: item.draftMedia?.draftMediaId ?? null,
    productionMedia: item.productionMedia?.filename ?? null,
    file: fileSignature(item.file),
  }
}

function fileSignature(file: File | null) {
  return file ? { name: file.name, size: file.size, type: file.type, lastModified: file.lastModified } : null
}

function formatDraftIntent(intent: string) {
  return intent === 'create_task' ? 'Create task' : intent === 'edit_task' ? 'Edit task' : intent
}

function draftSourceContext(draft: LoaderDraft) {
  const payload = draft.payload

  if (payload.projectMode === 'new') {
    return payload.projectName || payload.projectCode ? 'New project ' + (payload.projectCode || payload.projectName) : 'New project'
  }

  return payload.projectSelect ? 'Project ' + payload.projectSelect : 'No source context'
}

function formatDraftDate(value: string) {
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}

function TextInput({
  label,
  onChange,
  type = 'text',
  value,
}: {
  label: string
  onChange: (value: string) => void
  type?: 'number' | 'text' | 'url'
  value: string
}) {
  return (
    <label>
      {label}
      <input type={type} value={value} onChange={(event) => onChange(event.target.value)} />
    </label>
  )
}

function userLabel(user: LoaderUserOption) {
  return `${user.name} ${user.surname}`.trim()
}

function TrashIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" focusable="false">
      <path d="M9 3h6l1 2h5v2H3V5h5l1-2Zm1 6h2v9h-2V9Zm4 0h2v9h-2V9ZM6 9h12l-1 12H7L6 9Z" />
    </svg>
  )
}
