# Editable quad topology with ReQuad

For an assembled humanoid with a separate portrait and generated fingers, open [Character Workshop](CHARACTER_WORKSHOP.md) on the saved master and choose **Retopology → ReQuad · Organic**. That workflow adds regional density, optional preservation of Workshop finger loops and a PBR transfer with separate atlases.

**Prepare → ReQuad** creates a separate copy of a static model in Studio Desktop or an administrator's Server library. The Blender scene stores the editable mesh. The GLB contains the matching triangulated surface for preview, rigging and interchange. Use **Wireframe** on the prepared copy to see native edges without the GLB triangle diagonals.

## Desktop setup

Install Blender separately and make sure Studio detects it. Set `TRELLIS_BLENDER` to the full executable path if needed. Studio runs Blender in the background with factory settings. You can leave your interactive Blender preferences unchanged.

1. Download the matching archive from [ReQuad 0.11.3](https://github.com/mlstr0m/requad/releases/tag/v0.11.3). This third-party extension is distributed separately under GPL-3.0-or-later. Review its included license and third-party notices.
2. Check the SHA-256 digest before extracting the archive. Use `Get-FileHash -Algorithm SHA256` in PowerShell, `sha256sum` on Linux or `shasum -a 256` on macOS, followed by the archive path.
3. Extract the archive to a trusted directory outside the Studio library. On Unix, ensure the two engine files are executable.
4. Set `TRELLIS_REQUAD_DIR` to the absolute directory containing `blender_manifest.toml`, `__init__.py` and `engine/` in the environment that starts Studio. Restart Studio. The extension runs Python and native executables with your account's permissions, so use only a verified release.

| Archive | SHA-256 |
| --- | --- |
| `requad-0.11.3-windows_x64.zip` | `e27772ec0ef82259c1f66c64f9f224ca4f99a336730e5905661e55d615acae75` |
| `requad-0.11.3-linux_x64.zip` | `fa5f63eb1e109869308ebb2c27b21b0e3f245a8146fdc28aeec5a9256b70c5cb` |
| `requad-0.11.3-macos_arm64.zip` | `e5002ff8ad69649a792386c91aab43d2ecf36224b9955896cd645f30d55dc4c7` |

The archive list describes ReQuad platforms. Studio's own [source installation requirements](../INSTALLATION.md) still apply. Desktop checks the extension ID, version, platform, expected files, executables and Blender availability. It does not download the extension or verify hashes at launch. Unset the directory variable and restart Desktop to disable new ReQuad jobs.

## Server setup

1. Install Blender on the Server host. Download the matching [ReQuad 0.11.3 release](https://github.com/mlstr0m/requad/releases/tag/v0.11.3) listed above. Review its included license and third-party notices. The extension runs Python and native code with the service account's permissions.
2. In the configured Server data directory (the directory containing `server.sqlite3`), create `extensions`. Put the original ZIP there under its exact release name. For instance, a default Windows host uses `server-data/extensions/requad-0.11.3-windows_x64.zip`. Only trusted host operators should have write access. Leave the ZIP in place.
3. Sign in as an administrator with two-factor authentication. Open **Administration → Extensions** (`/server/admin#extensions`). Click **Check again** after replacing the archive. Click **Enable ReQuad** and refresh any open Studio tabs. The setting persists across restarts in `requad-control.json` in the Server data directory. New servers start with ReQuad disabled.

Both entry points require an administrator in their own workspace. The Server ignores `TRELLIS_REQUAD_DIR`. The control accepts only a boolean. The host checks the archive against the published SHA-256 for its platform. Each authorized worker verifies the exact bytes it extracts into temporary storage. Blender uses the private copy for that job.

Jobs use the normal Server queue and reserve disk space. Server checks access again before starting a queued job. **Disable ReQuad** blocks new work. Queued ReQuad tasks that reach the front while disabled end with an error and release their reservations. A calculation already running can finish. Saved copies, wireframes and their locally verified native Blender scenes remain usable.

## Workflow and limitations

Choose a completed, unrigged mesh without animation or shape keys. Start with **5,000 quads**. The target range is 100–100,000, and the final count depends on the mesh. The worker uses the Organic preset, joins imported mesh parts in their shared world coordinates and welds coincident seam vertices. Turn off **Remove duplicate inner shells** for intentional hollow linings. Cleanup only considers a closely matching second closed shell with opposite orientation.

Inspect the result in wireframe, check texture seams and compare small parts against the original. UVs and material assignments are projected from the source. Fine details can soften, especially at lower budgets. The model details show quad percentage, vertex valence, boundary and other non-manifold edges. A mostly quad mesh can still need manual work before animation.

Rig the prepared copy using **Animate**. Blender exports and standard animation edits restore the original quad mesh when geometry, material assignments and skin weights agree. Keep the native Blender files in the library and their local SHA-256 receipts in Studio state. Uploaded library archives alone cannot authorize a Blender scene for reuse. After transferring a collection to another installation, run ReQuad on the source again. Editing the GLB topology separately can invalidate that correspondence.

## Local API and tests

Desktop and authorized Server sessions report `requad: true` in `GET /api/status` when configured. Inspect a source with `GET /api/jobs/{id}/requad` and send `{"target_quads":5000,"clean_shells":true}` to the same route with POST. A successful response returns HTTP 202 and the new job ID. Poll `GET /api/jobs/{id}` on the new job. Its `/requad/edges` route serves pairs of XYZ points in glTF coordinates as little-endian 32-bit floats, 24 bytes per edge.

To check the Server integration, set `TEST_REQUAD_ARCHIVE` to the local path of the original ZIP and run `python -B tests/character_workshop.py --server-requad`. The test uses two temporary accounts and exercises both Blender workflows, queue revocation, package verification and native exports.

Run `python -B tests/requad.py` in the Workshop environment for API and configuration checks. Add `--blender` with the verified extension configured to exercise a generated textured fixture, shell cleanup, native edges, weight transfer and Blender export. No model downloads are required.
