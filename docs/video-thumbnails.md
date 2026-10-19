# Video thumbnails


`make deploy-dev`, `make deploy-prod`, and their seeded variants automatically
run `scripts/ensure_ffmpeg.ps1` on the target server before migrations or the
release switch. It reuses a working installation, or downloads the pinned Gyan
Windows essentials package on the deployment workstation, verifies its SHA256,
and copies it through the existing PowerShell remoting session. The server
verifies the checksum again and installs it under `%ProgramFiles%\DesignAtlas\ffmpeg`. Existing compatible
installations are retained; upgrades to the pinned package are deliberate edits
to the version, URL, and checksum in `scripts/ffmpeg-package.json`.

Provisioning verifies actual H.264 and WebP encoding, adds the binary directory
to machine PATH once, and passes its absolute path and PATH explicitly into IIS.
The normal deployment app-pool restart applies these settings without a server
reboot. Rollback retains the same FFmpeg configuration. A download, checksum,
or encoder failure stops deployment before the active release changes.
The installer extracts only `ffmpeg.exe` and package licence/readme files directly
into a new installation directory, avoiding package moves and unused ffprobe/ffplay
executables. Transient Windows file-sharing locks are retried during cleanup.
A locked temporary folder produces a cleanup warning instead of hiding the
installation result. Existing FFmpeg processes are not stopped.

The deployment account needs administrator rights on the server. Only the
deployment workstation needs HTTPS access to
[the Gyan build host](https://www.gyan.dev/ffmpeg/builds/), a Windows build provider
[linked by FFmpeg](https://ffmpeg.org/download.html). For offline provisioning,
run the script on the server with `-ArchivePath` pointing to the exact pinned ZIP;
it still verifies the checksum. The next deployment will reuse that installation.
Alternatively, set `$env:FFMPEG_ARCHIVE_PATH` to a local pinned ZIP before running
`make deploy-dev`, `make deploy-prod`, or `make deploy-all`. Direct calls to
`scripts/remote_install.ps1` also accept `-FfmpegArchivePath <local-zip>`.
Neither route requires server internet access; checksum validation remains mandatory.

To check an already deployed server without installing or changing PATH:

```powershell
Invoke-Command -ComputerName YOUR_SERVER -ScriptBlock {
    & 'C:\inetpub\sites\design-atlas-dev\current\scripts\ensure_ffmpeg.ps1' -CheckOnly
}
```

Use `design-atlas` instead of `design-atlas-dev` for the production site's script. Both sites
currently deploy to YOUR_SERVER and can share the machine installation. The scripts
are retained in releases after the first deployment with this change.
For isolated local checks, use `-InstallRoot <test-directory> -PathScope Process`;
this does not persist machine PATH. `FFMPEG_BINARY` can still select a compatible
existing executable explicitly. The IIS identity needs permission to execute it
and write temporary files and Draft Media.

Thumbnail uploads accept MP4, MOV, and WebM files up to 100 MiB. Saving a Draft
encodes once to silent H.264 MP4 and generates a WebP poster. Publication and
Preview reuse the prepared media. Clips retain their duration; the loader
recommends 20 seconds. Encoding uses a centered 4:3 crop, no upscaling, a maximum
640 x 480 frame and 24 fps, CRF 28, and an 800 kb/s bitrate ceiling with a
1,600 kb buffer. Roughly 2 MB per 20 seconds is a target, not a fixed file-size
promise. Fast-start metadata allows playback before the whole file downloads.

The encoder has a 90-second timeout plus 10 seconds for poster generation,
within the deployment scripts' 120-second IIS request timeout. Long or complex
uploads may need a shorter clip; an encoding failure leaves the saved thumbnail
unchanged. IIS permits 200 MiB per request, including all other uploaded media.

Cards fetch video only while visible, detach offscreen sources to stop buffering,
and show posters when motion is reduced or autoplay is unavailable. Production
`thumbnailUrl` remains the poster URL for videos; `thumbnailVideoUrl` is optional.
GIF uploads retain their frames and timing and loop indefinitely, without WebP
conversion. This applies to thumbnails and content images. GIF thumbnails include
a separate PNG `thumbnailPosterUrl` for reduced-motion and offscreen display.
Previously flattened GIFs must be uploaded again to restore animation.

Run the real encoding tests with `FFMPEG_BINARY` configured:
`uv run --with pytest pytest tests/backend/test_video_thumbnails.py`.
The browser tests in `frontend/tests/e2e/video-thumbnails.spec.ts` exercise a
48-card grid on desktop and mobile, using a small generated video fixture.
