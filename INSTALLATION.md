# Installation and recovery

Using or building the unsigned Windows Setup? See the
[Windows installer guide](docs/WINDOWS_SETUP.md). The instructions below apply
to the source installation.

The full generation setup below targets **Windows x64**. TRELLIS generation runs in native Windows Python;
UniRig runs in a separate **WSL2 Ubuntu 22.04** environment. Blender is used in private
background processes for conversion and preparation. The web interface is local.

## Apple silicon Workshop preview

For local mesh preparation on macOS, install native arm64 Python 3.11,
[uv](https://docs.astral.sh/uv/), Node.js and npm. From a source checkout run

```sh
python3 installer/setup.py --workshop-only --uv "$(command -v uv)"
python3 installer/setup.py --workshop-only --verify-only
.venv/bin/python app.py
```

Open [the local Workshop](http://127.0.0.1:7860). Import a GLB from **My models**.
The Workshop installer creates two Python environments, installs web assets
and checks CPU mesh reduction. This preview does not install GPU generation,
AI models or rigging. For the optional motion files, run
`python3 installer/setup.py --animations-only`.

Blender 5.2 LTS enables conversion and Blender-dependent steps. Workshop checks
the usual Applications locations for Blender and Chromium-based browsers
used for Collection thumbnails. For custom paths, set `TRELLIS_BLENDER`
or `TRELLIS_PREVIEW_BROWSER` to an executable before launch.

Optionally set `TRELLIS_WORKSHOP_IMPORT_DIR` to the absolute path of a dedicated
output folder before starting the process. The import dialog will offer to copy
the most recently modified GLB in that folder. This is off by default. It runs
only in macOS Desktop and does not monitor the folder in the background.

### Optional Dock launcher

With the Xcode command line tools on macOS 13 or later, run
`installer/macos/build.sh` after installing Workshop. Open the locally built
`installer/macos/TRELLIS Workshop.app` or copy it to Applications.
It runs this checkout on loopback port 17865 and opens the default browser.
Keep the checkout in place and rebuild the launcher if you move it.
The app contains your checkout path and is ad-hoc signed for local use.
Quit from the Dock after jobs finish. The launcher leaves independently
started servers running. **Show Log in Finder** opens the startup log.

## Prerequisites

| Item | Requirement |
| --- | --- |
| Windows | Windows 11 x64 is the reference system. WSL2 hardware virtualisation must be enabled for rigging. |
| GPU | NVIDIA CUDA GPU. The validated full setup is RTX 4070 Ti / 12 GB VRAM. 16 GB+ gives more headroom. CPU-only, AMD and Apple GPU generation are not supported by this installer. |
| Driver | Current NVIDIA Windows driver compatible with PyTorch's CUDA 12.8 runtime. Use the [official driver installer](https://www.nvidia.com/Download/index.aspx). A separate native CUDA Toolkit/compiler is not required by the supplied Windows wheels. |
| RAM | 32 GB recommended. Memory demand depends on resolution, mesh size and export/preparation settings. |
| Disk | 80 GiB free recommended for a full setup, including model/package caches and initial outputs. The full pinned model/animation download is about 20.6 GiB. Your collection needs additional storage. |
| Node.js | Current LTS x64 release, version 22 or newer, with npm. [Official installer](https://nodejs.org/en/download). |
| Blender | Install Blender 5.2 LTS x64, the validated version family. [Blender downloads](https://www.blender.org/download/). |
| WSL | WSL2 with a working Ubuntu-22.04 distribution and Linux user account for UniRig. Native-only setup is available with `-SkipRig`. |
| Browser | Current Edge or Chrome recommended. Turntable video export requires WebCodecs. |
| Network | HTTPS access to GitHub, Hugging Face, PyPI, PyTorch wheels, PyG wheels and OpenGameArt during installation. |

**Python 3.11 and uv are provisioned privately by the installer.** You do not need
Conda, a global Python installation or Git when installing from the source ZIP.
The source ZIP does not contain the engines, model weights or Python environments.
The Windows port and UniRig use different PyTorch/CUDA versions in separate environments.

**Optional motion generation:** the persistent **My animations** library is included
in Studio. Setup can optionally install the Kimodo CPU runtime after you select
it and accept the separate model licences. It needs an initialized WSL2 Linux x64
distribution with Python 3.10+, glibc 2.35+ and an AVX2/FMA/F16C CPU. Allow another
12 GiB free inside WSL; its approximately 9.3 GB of weights are additional to the
storage estimates above. Kimodo itself requires no NVIDIA GPU or CUDA. See
[Motion generation](docs/MOTION_GENERATION.md). Previously saved motions remain
reusable when the optional engine is unavailable.

**Optional Hi3D detail refinement:** Windows Setup can install the pinned Hi3D
runtime and weights after checking the NVIDIA GPU and prompting for the model
terms. Follow the [Hi3D guide](docs/HI3D.md) for eligibility, storage and manual
configuration on a source installation.

The source workflow below uses the pinned Torch 2.5/CUDA 12.4 UniRig
environment, validated on an Ada GPU. The packaged Windows Setup selects a
separate experimental profile for GeForce Blackwell. See the
[Windows Setup GPU matrix](docs/WINDOWS_SETUP.md#gpu-profiles).
`-SkipRig` leaves the native Windows generation workflow available.

## Prepare Windows

Install Node.js and Blender using their official installers. If you use WinGet,
these commands open the corresponding package installation flow:

```powershell
winget install --exact --id OpenJS.NodeJS.LTS
winget install --exact --id BlenderFoundation.Blender
```

Close and reopen your terminal after changing PATH. Check `node --version` and
`npm --version`. If Blender is installed in an unusual location, set the executable
path for the current terminal before setup/startup:

```powershell
$env:TRELLIS_BLENDER = 'D:\Applications\Blender\blender.exe'
```

### Prepare WSL for rigging

From an **Administrator PowerShell**, install WSL if needed:

```powershell
wsl --install -d Ubuntu-22.04
```

Restart Windows if requested. Open Ubuntu once, create your Linux username and
password, then let Ubuntu complete first-run setup. Update its package index:

```powershell
wsl -d Ubuntu-22.04 -- sudo apt-get update
wsl -d Ubuntu-22.04 -- nvidia-smi
```

The second command should see your Windows NVIDIA GPU. WSL uses the Windows driver;
**do not install a separate Linux NVIDIA display driver inside WSL**. See Microsoft's
[WSL installation](https://learn.microsoft.com/windows/wsl/install) and
[GPU compute guide](https://learn.microsoft.com/windows/wsl/tutorials/gpu-compute).
The Studio installer does not reboot Windows or accept the Linux first-run prompts
for you. Once these prerequisites are ready, the remaining installation is scripted.

For **Kimodo only**, finish WSL's first-run setup, then use the optional motion
installer. The NVIDIA GPU check above is for UniRig; Kimodo does not require it
or the `apt-get update` command. Its portable build tools are installed privately.

## Automatic installation

1. Download the repository ZIP or clone the repository.
2. Extract to a short, writable local path such as `C:\AI\TRELLIS-Studio`.
   Avoid network shares, cloud-synchronised folders and very long paths.
3. Double-click **Install TRELLIS Studio.cmd**.
4. Read `licenses/DINOv3-LICENSE.md`. Type `ACCEPT` only after you agree.
5. Leave the window open. Large first-time downloads and Python packages can take
   considerable time. On an error, correct the reported problem and run it again.
6. After verification, the launcher opens the application. Later launches only
   require **Open TRELLIS.cmd**.

Equivalent PowerShell command:

```powershell
.\Install-Studio.ps1
```

The `.cmd` entry point uses a process-local PowerShell execution-policy setting to
run the checked-out script; it does not change the machine's execution policy.

### What the installer does

1. Downloads **uv 0.13.7** from Astral's pinned release and checks SHA-256 before
   executing it. Installs a private CPython 3.11 under `.tools/python`.
2. Retrieves the pinned Windows TRELLIS port and UniRig source archives. Verifies
   hashes, validates archive paths and preserves upstream license files.
3. Applies the necessary Studio O-Voxel adapters: namespace integration, the
   pure-PyTorch UV rasteriser and the validated texture/mesh finishing changes.
4. Creates `.venv` for native inference/UI and `.mcp-venv` for the agent bridge.
   Installs pinned native PyTorch/CUDA/xformers, project dependencies and the three
   required Windows mesh wheels from the pinned source archive.
5. Runs `npm ci --omit=dev --ignore-scripts` for Three.js and Swagger UI.
6. Downloads **512 and 1024 TRELLIS checkpoints**, DINOv3 conditioning assets,
   U2-Net background-removal weights, UniRig skeleton/skin checkpoints and the two
   free Quaternius Standard animation packs. Downloads support HTTP resume and
   verify expected size and SHA-256 before becoming completed files.
7. Creates personal runtime configuration only when absent. Installs UniRig into
   the Linux user's `~/.local/share/trellis-unirig`, keeping its Python separate.
   Required Linux shared libraries are extracted into that private runtime.
8. Checks native CUDA/imports, Blender, the animation catalogue, MCP and UniRig.

UniRig's transformer architecture configuration is created locally. Inference
loads UniRig's own checkpoint; it does not download pretrained OPT language-model
weights, a text tokenizer or an extra Hugging Face configuration on first use.

The installer does not run the upstream all-purpose installer. Background removal
uses **rembg/U2-Net**, and TRELLIS generation's UV baking path uses its **MIT PyTorch
rasteriser**. Optional research-only upstream render packages and RMBG-2.0 weights
are not installed by the Studio dependency selection.

### CPU texture projection and baked game copies

The Workshop setup includes the CPU libraries for texture projection and
**PyMeshLab 2025.7.post1** for reducing a selected static HD model. Full Studio
includes the same dependencies. PyMeshLab is downloaded from its published
Windows CPython 3.11 wheel (about 55 MB); neither that wheel nor Blender is
embedded in the Setup executable. Setup checks the exact PyMeshLab version and
executes a small real reduction before recording the Workshop as ready.

Texture projection does not require Blender or CUDA. **Baked game copies also
require Blender**, which creates new UVs and transfers the selected HD model's
base colour, metallic/roughness and optional tangent-space normals. Install
Blender 5.2 LTS separately. Standard installations under `Program Files` are
detected automatically; for a portable installation, set `TRELLIS_BLENDER` to
the full `blender.exe` path before starting Studio or Server. Workshop remains
usable without Blender and explains which preparation operations need it.

Desktop users and Server administrators can optionally configure [ReQuad for editable quad topology](docs/REQUAD.md).
This separate Blender extension enables **Prepare → ReQuad** and the ReQuad engine in **Character Workshop**.

For an existing source installation, close Studio/Server and refresh only the
Workshop dependencies without downloading AI models:

```powershell
.\Install-Studio.ps1 -WorkshopOnly -NoLaunch
.\Install-Studio.ps1 -WorkshopOnly -VerifyOnly
```

For an installed Windows release, stop its running services and rerun Setup
over the same installation folder. Setup and the Desktop launcher detect changed
dependency pins through the Workshop marker. Existing collections, account data
and configuration remain separate from these dependency files. A small test bake
is still recommended on each machine; setup verification is not a full bake.

PyMeshLab retains its [GPL-3.0 licence](https://github.com/cnr-isti-vclab/PyMeshLab/blob/main/LICENSE)
and [upstream attribution](https://pypi.org/project/pymeshlab/2025.7.post1/).
Blender retains its own GPL and third-party notices. See
[third-party notices](THIRD_PARTY_NOTICES.md). Neither dependency is relicensed
under the Studio code's MIT licence.

A model/configuration already present with the expected hash is reused. A completed
file with a different hash is preserved and reported; it is not silently replaced.
Partial downloads use `.part` files. User models, trash, profiles and collection
state are not installer cleanup targets. Source directories from an unknown setup
are left alone with an error so that a manual migration can be reviewed.

### Options

```powershell
# Print the pinned download manifest without installing anything.
.\Install-Studio.ps1 -Plan

# Native generation/import/export + MCP; omit UniRig source/weights/environment.
.\Install-Studio.ps1 -SkipRig

# Install without opening a browser when finished.
.\Install-Studio.ps1 -NoLaunch

# Select an already configured WSL distribution.
.\Install-Studio.ps1 -WslDistribution Ubuntu-22.04

# Recheck an installed setup without changing dependencies.
.\Install-Studio.ps1 -VerifyOnly
# Use -SkipRig too when checking a native-only installation.

# Workshop plus optional CPU motion generation; asks for model-licence acceptance.
.\Install-Studio.ps1 -WorkshopOnly -WithKimodo -NoLaunch

# Select a configured WSL2 distribution specifically for Kimodo.
.\Install-Studio.ps1 -WorkshopOnly -WithKimodo -KimodoDistribution Ubuntu-22.04 -NoLaunch
```

`-AcceptDinoV3License` is available for users who have already read and accepted
those exact terms, including scripted deployment under their own authority. It
must not be supplied by another agent as a substitute for your decision.

`-WithKimodo` is opt-in. It installs the pinned CPU runtime, portable build tools,
weights and reference skeleton, validates a short motion, then writes the local
configuration. `-AcceptKimodoModelLicenses` is available for users who have already
read and accepted the NVIDIA and Meta terms. Without it, the console asks for
consent. The option does not install WSL or change Linux system packages. To add
or resume it later, double-click **Install Kimodo.cmd**. A custom runtime
configuration is preserved; an invalid configuration is reported for review.
The [motion setup guide](docs/MOTION_GENERATION.md#optional-automatic-installation-on-windows)
describes storage, prerequisites and manual configuration.

`config/runtime.json` stores the selected WSL distribution. Preserve or review it
when changing distributions. `TRELLIS_UNIRIG_ENV` can select a different Linux
runtime directory; set it within the selected WSL user's environment.

## Pixal3D generation profiles

On Windows, run Setup in the Studio installation folder and choose the Pixal3D profiles you plan to use. You can also add them later from **Components**. These entries use the restored native Pixal3D worker and native finishing paths. Setup checks the applicable model terms and reuses compatible files in the installation's model directories.

- **High Detail · Pixal3D · Multi-view** takes a front image and one to three additional views and targets two million triangles.
- **Game Asset · Pixal3D · Multi-view** takes the same views and targets 12,000 triangles with baked normals.
- **High Detail · Pixal3D · Four-view turnaround** takes front, left, back and right images, either separately or in a horizontal sheet. It uses native Pixal3D 1536 geometry, High Detail finishing, a two-million-triangle target and UltraTex 4K.

Keep the subject's pose, framing and scale consistent. The earlier Pixal3D ComfyUI adaptations are deferred; stored jobs retain their recipes and outputs. The native worker still requires its complete pinned weight manifest, including the legacy texture VAE. Selecting UltraTex for materials does not make that file removable.

Choose the profile before adding images in Create. Multi-view profiles offer **Generate views** from the front reference, followed by a review where you select candidates to apply. Profiles requiring clay offer **Generate clay** and a colour/clay comparison. Both tools reuse native UltraTex's FLUX checkpoints. Windows Setup prepares their native image-editing runtime for selected Direct3D profiles. A Direct3D-only install already shares the FLUX backbone and VAE, but Setup must add the pinned Qwen3 Q4 text encoder if absent (4.68 GiB); Direct3D materials use Q6. Existing native UltraTex installations reuse all three files. On an existing installation, use Components or repair for the selected profile if unavailable. The image buttons do not install dependencies or download weights. Check inferred details before starting 3D. [Clay workflow](docs/IMAGE_CLAY.md) · [Generated views](docs/IMAGE_VIEWS.md) · [All twelve profiles and engine requirements](docs/NATIVE_PROFILES.md)

## Apple silicon rigging

For an existing Workshop installation on macOS, see [Optional UniRig CPU rigging](docs/UNIRIG_MAC.md) for a separate offline runtime and local Blender export.

## Linux (native, NVIDIA)

This section covers a source installation on **Ubuntu 24.04 x86_64** with an NVIDIA GPU, without WSL. UniRig rigging runs natively on Linux.

**Pixal3D and Character Part.** The restored native Pixal3D profiles await Linux qualification. The development flags `--with-pixal-comfy` and `--with-pixal-comfy-hd` prepare the deferred ComfyUI adaptations, not the current native catalogue. Game Asset · Pixal3D · Multi-view and Game Asset · TRELLIS.2 · Character Part also require WTiVo binaries currently supplied for Windows. [Linux status](docs/NATIVE_PROFILES.md#linux-pixal3d-and-character-part)

### Prerequisites

| Item | Requirement |
| --- | --- |
| Driver | NVIDIA driver 570.26 or newer. |
| CUDA toolkit | CUDA toolkit **12.8** with `nvcc`, at `/usr/local/cuda` by default. Set `CUDA_HOME` if it is elsewhere. RTX 50-series (Blackwell, `sm_120`) needs 12.8 or a later 12.x release; earlier toolkits cannot compile for it. |
| Tools | `git`, `curl`, a C/C++ compiler (`build-essential`), Node.js with npm, and `iproute2` (provides `ss`). |
| Blender | Blender 5.2 LTS, on `PATH` as `blender`, or extracted to `.tools/blender/` so that `.tools/blender/blender` exists. |

The driver and the toolkit are separate installs. The driver runs the GPU, and `nvidia-smi` shows its version; the "CUDA Version" in that output is the newest CUDA the driver supports, not an installed toolkit. The toolkit provides the `nvcc` compiler that builds CuMesh, FlexGEMM and O-Voxel; check it with `nvcc --version`. The default plan uses PyTorch 2.8 built for CUDA 12.8, so install toolkit 12.8 to match. Do not use a CUDA 13 toolkit with this plan: PyTorch's extension build stops when the toolkit's major version differs from the one PyTorch was built with.

### Installation

```bash
./install-studio.sh
```

The installer asks you to read `licenses/DINOv3-LICENSE.md` and accept the DINOv3 licence. To accept without the prompt, add `--accept-dinov3-license` after reading that file. Other options: `--skip-rig`, `--rig-only`, `--workshop-only`, `--verify-only`, `--no-launch`, `--plan`. `--with-kimodo` is Windows-only.

The installer downloads a checksum-verified uv and a private Python 3.11, installs the pinned PyTorch 2.8 (CUDA 12.8) stack, and compiles CuMesh, FlexGEMM and O-Voxel for the GPU it runs on. The compile takes a while. `MAX_JOBS` limits parallel compile jobs (default 8), and `TORCH_CUDA_ARCH_LIST` overrides the target architectures, for example `8.6;12.0`.

**Multi-GPU machines:** CUDA and `nvidia-smi` number cards differently, so select the card by UUID, not index. `nvidia-smi -L` lists the UUIDs. Then prefix install and start with `CUDA_VISIBLE_DEVICES=GPU-xxxxxxxx-...`. Index values are refused unless `CUDA_DEVICE_ORDER=PCI_BUS_ID` is also set.

On Windows, the GPU chosen in Setup (or a `CUDA_VISIBLE_DEVICES=GPU-...` pin) is also used for `nvidia-smi`, and Studio passes it to UniRig in WSL through `WSLENV`, so rigging stays on the same card. This covers UniRig only: the optional UniMate animation install still requires exactly one NVIDIA GPU visible to Windows and WSL2.

**Newer PyTorch (experimental, Linux):** set `TRELLIS_TORCH_PLAN=torch213-cu130-linux` before installing to use PyTorch 2.13 with CUDA 13.0 (with xformers 0.0.35 and triton 3.7.1). It needs NVIDIA driver 580 or newer (CUDA 13.1 and later toolkits need a newer driver; see NVIDIA's release notes), the CUDA 13 toolkit (`CUDA_HOME=/usr/local/cuda-13.x`), and a GPU with CUDA capability 7.5, 8.6, 8.9 or 12.0. On Ubuntu 26.04 the default plan cannot be built: its gcc 15 is newer than CUDA 12.8 supports, and with gcc 13 the CUDA 12.8 headers conflict with glibc 2.43's math headers. Use this plan there. The choice is saved in `config/runtime.json`. To go back, run the installer again with `TRELLIS_TORCH_PLAN=default` (and a CUDA 12.8 toolkit). This plan builds its patched copies of CuMesh, FlexGEMM and O-Voxel under `.build/torch213-cu130-linux/`, so the engine source and the default plan's build cache are not modified.

### Direct3D V3 on Linux

The optional Max Detail, Multiview, Low Poly and Low VRAM profiles use Studio’s managed Hi3D engine and UltraTex. On Linux x86_64 they require an NVIDIA GPU supported by that engine, a CUDA 13-compatible driver, **CUDA Toolkit 13.0** with `nvcc`, and a compatible C++ compiler. The base Studio default build uses CUDA 12.8. Both toolkits can coexist. Set `TRELLIS_DIRECT3D_CUDA_HOME` to select the 13.0 toolkit specifically for Direct3D.

```bash
TRELLIS_DIRECT3D_CUDA_HOME=/usr/local/cuda-13.0 ./install-studio.sh --with-direct3d --no-launch
```

The option includes Hi3D, asks for the model agreements, and uses the existing Studio `models/` directory. On an existing installation, `.venv/bin/python -I -B installer/install_direct3d.py --root . --verify-only` checks this component offline. Studio exposes the four profiles once the managed engine, compiled node packages and model files are present. Linux generation and texture quality still await hardware qualification. [Direct3D recipes, storage and model terms](docs/DIRECT3D_V3.md)

### Starting and stopping

Run `./start-studio.sh [--no-browser]` to start and `./stop-studio.sh` to stop. Stop never interrupts a running generation or export; it exits with a message instead.

The server listens on `127.0.0.1` only: UI and API on port 7860 (`TRELLIS_PORT`), MCP bridge on port 7861 (`TRELLIS_MCP_PORT`). From another machine, run `ssh -L 7860:127.0.0.1:7860 <host>`, then open http://127.0.0.1:7860.

## Starting, stopping and connections

Double-click **Open TRELLIS.cmd** or **Ouvrir TRELLIS.cmd**. The launcher checks
UniRig and Blender, starts/reuses the local services and opens Studio:

- UI/API: `http://127.0.0.1:7860`
- MCP HTTP: `http://127.0.0.1:7861/mcp`
- Reference: `http://127.0.0.1:7860/developers`

If the launch fails, the command window stays open with the error. You can also run **Open TRELLIS.cmd** from an existing Command Prompt.

An unrelated process using either port is preserved and reported. The launcher
waits for active Studio computation before replacing an outdated backend. Engine
weights load on demand; starting the interface does not keep both engines on the GPU.

Use the Studio stop control or **Stop TRELLIS.cmd** (or **Arreter TRELLIS.cmd**) to stop its API. The lightweight
HTTP MCP bridge is independent and can remain available for discovery; asset tools
need the API to be running. STDIO MCP connections are owned by their client process.
A bridge left running from a different version needs a manual restart; the launcher
does not forcibly kill an unrelated port owner. See [MCP setup](docs/MCP.md).

## Collection previews

Studio renders missing textured and clay thumbnails while the host is idle.
The default renderer uses Edge, Chrome or Chromium. On a host without a
compatible browser, set `TRELLIS_PREVIEW_RENDERER=blender` in the environment
of the Studio backend and restart it. Use Blender 5.2 LTS. Set
`TRELLIS_BLENDER` to the executable if Studio cannot find it.

Blender runs in a separate offline process using Cycles on the CPU. Materials
and lighting can look different from the interactive viewer. Existing cached
pairs remain available when switching renderers. If Blender is unavailable,
uncached cards keep their reference image. Unset `TRELLIS_PREVIEW_RENDERER`
and restart Studio to return to the default renderer.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Node/npm not found | Install Node LTS, reopen the terminal, check PATH. |
| Blender not found | Install Blender or set `TRELLIS_BLENDER` to its executable. |
| CUDA unavailable / driver too old | Check `nvidia-smi`, update the official Windows NVIDIA driver, restart if requested. |
| WSL distribution missing | Complete WSL installation and Ubuntu first-run setup, then rerun the installer. |
| UniRig check fails | Inspect `logs/unirig-demarrage-erreurs.log`, confirm WSL GPU access and the selected distribution. The Windows-only workflow can be installed with `-SkipRig`. |
| `apt-get download` cannot find a package | Run `sudo apt-get update` in the selected Ubuntu distribution and retry. |
| Incomplete download / network timeout | Re-run the same command. Keep the matching `.part` file to resume. |
| Checksum mismatch | Preserve existing user files. Remove only the specifically reported download/`.part` file after checking the error, then retry from the pinned manifest. |
| Existing source directory is unrecognised | Do not overwrite it. Use a new empty installation folder or review its provenance before migrating. |
| Out of GPU memory | Finish other GPU tasks, try 512 geometry and lower settings, then retry explicitly. Do not assume more VRAM is available from a lower target triangle count alone. |
| Out of system RAM / disk | Free space outside the user library or reduce batch/output complexity. Keep collection backups. |
| Model looks damaged / motion deforms poorly | Inspect geometry, skeleton and skin weights. Technical success does not guarantee an accepted asset. |
| Turntable export unavailable | Use a current Edge/Chrome with WebCodecs. PNG capture remains available independently. |
| Tools absent in an existing agent chat | Reload the MCP connection or open a new chat after registration. |

## Updating and uninstalling

Use Studio's collection backup before updating. Download/merge source updates while
preserving ignored personal directories, and rerun the installer for its pinned
runtime requirements. Do not move an installed virtual environment to a different
path and expect it to remain portable; recreate it in the new location instead.

To uninstall, stop the Studio services, export any collection you want to keep,
and remove the installation folder yourself. UniRig's Linux environment lives
separately under `~/.local/share/trellis-unirig`; remove it only if no other Studio
installation uses it. Never uninstall the user's WSL distribution or shared GPU
software as an automatic Studio cleanup step.

## Validation scope

The application has been exercised on the reference Windows/RTX workstation, with
isolated API, model/export and MCP checks. The installation manifest pins the exact
engine archives and downloaded asset hashes. Installer validation does not replace
trying a full generation and rig on your specific hardware. Report the stage and
redacted logs when requesting support; do not upload your personal library or tokens.
