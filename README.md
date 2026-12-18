<p align="center"><img src="web/trellis-mark.svg" width="64" alt=""></p>
<h1 align="center">TRELLIS Studio</h1>
<p align="center"><strong>From reference images to editable 3D assets, on your own machine.</strong></p>
<p align="center"><a href="https://github.com/yoslo59/TRELLIS-Studio/releases/latest"><strong>Download Windows Setup</strong></a> · <a href="#product-demo">Watch the demo</a> · <a href="#linux-source-install-preview">Linux preview</a> · <a href="#generation-profiles">Explore profiles</a></p>

<p align="center">
  <a href="https://github.com/sponsors/yoslo59"><img src="docs/sponsor-button.png" width="320" alt="Sponsor development and help keep TRELLIS Studio free"></a>
</p>

<p align="center"><a id="product-demo"></a><a id="30-second-demo"></a><strong>One Image</strong> · 1:49 · <a href="https://www.youtube.com/watch?v=xMg7co4HIB0">Watch on YouTube</a> · Turn on sound for the English narration.</p>

https://github.com/user-attachments/assets/266261f9-b78b-4969-8b31-f5d90c2949d2

See how TRELLIS Studio 3.22 generates new views and a clay reference from a single image. Follow the workflow graph, compare clay, wireframe and textured models, then see Mara go from rigging to a NEON BREACH chase rendered in Blender.

[Download the film with optional English captions (1080p MP4, 45 MB)](docs/demo/studio-overview.mp4?raw=true&v=3.22)

Generate textured characters, props and architecture. Refine materials and geometry, rig humanoids and creatures, then export to Blender, Unity or Unreal Engine. TRELLIS Studio is an independent community application built around **Microsoft TRELLIS.2** and **UniRig**. The Studio code is [MIT licensed](LICENSE).

## What’s new in 3.22.0

- Generate a clay reference directly from the loaded colour image for profiles that need one, using the installed FLUX texture weights.
- Generate missing left, back and right views, then inspect and select the candidates before applying them to a Multi-view profile.
- Choose from twelve consistently named profiles. The three Pixal3D entries use their earlier native workflows again; the Pixal3D ComfyUI adaptations are deferred. Existing jobs keep their recipes and outputs.

[3.22.0 release notes](docs/RELEASE_3.22.0.md) · [Clay reference workflow](docs/IMAGE_CLAY.md) · [Generate and review views](docs/IMAGE_VIEWS.md) · [Generation profile reference](docs/NATIVE_PROFILES.md)

## Studio interface

![TRELLIS Studio showing the Image to 3D settings alongside a textured radio workstation in the 3D preview](docs/screenshots/studio-3d.jpg)

## Get started

1. Download Windows Setup and verify the unsigned executable against `SHA256SUMS.txt`. [Latest release](https://github.com/yoslo59/TRELLIS-Studio/releases/latest)
2. Choose **Desktop** for one user or **Server** for separate, approved browser accounts. Both include **Workshop** for GLB import, viewing and library management. Standard animation clips and UniRig are optional. [Windows Setup](docs/WINDOWS_SETUP.md) · [Server setup](docs/SERVER.md)
3. Check your GPU, driver and disk space on **Check this PC**. On **Generation profiles**, leave all twelve unchecked to use Workshop alone, or select the profiles you plan to run. Setup suggests **High Detail · Hi3D · 1024** on a new compatible NVIDIA system. Low Poly · Hi3D · 1024, Game Asset · Pixal3D · Multi-view and Game Asset · TRELLIS.2 · Character Part also require Blender. [Hardware and profile requirements](docs/WINDOWS_SETUP.md#standalone-generation-profiles)
4. Review **Model agreements** before downloading weights. All twelve profiles use DINOv3 and FLUX.2 Klein Base 9B for UltraTex. The FLUX weights have non-commercial terms. The three Hi3D profiles also require the Hi3D agreement. **High Detail · TRELLIS.2** and both High Detail Pixal3D profiles additionally require the MeshLib agreement. Setup verifies existing files and shares compatible weights across selected profiles. [Model agreements and sources](THIRD_PARTY_NOTICES.md)
5. Open **Create → Start with a goal** to choose a profile for your images, or import a GLB into Workshop. **User guide** in the sidebar opens the illustrated instructions in either edition.

**Text-to-motion is optional.** Setup offers **Kimodo** on CPU and **UniMate** on compatible NVIDIA CUDA hardware. Both use WSL2. The UniMate checkpoint is licensed for non-commercial use under CC BY-NC 4.0. Check the hardware, storage and model terms before selecting either component. [Motion generation setup](docs/MOTION_GENERATION.md)

Use **Repair or resume components** after an interrupted download. Setup verifies downloads with SHA-256. The uninstaller can stop its own idle local services and keeps the library. [Repair and uninstall](docs/WINDOWS_SETUP.md)

### Install from source

The source installers on `main` use Node.js for the viewer. The default local ports are 7860 for Studio and 7861 for MCP. Read and accept the DINOv3 license only if you agree to the terms.

- **Windows.** Download the source ZIP or clone the repository. Run **Install TRELLIS Studio.cmd**, then **Open TRELLIS.cmd**. Setup does not enable WSL features or replace GPU drivers. On multi-GPU systems, UniRig can use the card selected in Setup or pinned by UUID when it runs in WSL2. UniMate still requires a single NVIDIA GPU visible to both Windows and WSL2. [Source ZIP](https://github.com/yoslo59/TRELLIS-Studio/archive/refs/heads/main.zip) · [Windows source guide](INSTALLATION.md)

### Linux source install (preview)

The source archive includes the Linux installer. The downloadable Setup executable is for Windows x64.

For **Workshop + Hi3D**, use Ubuntu 24.04 x86_64, an NVIDIA driver that supports
CUDA 13.0, Node.js 22+ with npm, and the Linux system tools below. Install
[Blender 5.2 LTS](https://www.blender.org/download/) on `PATH` or set
`TRELLIS_BLENDER` to its executable to enable **Low Poly · Hi3D · 1024**.

```bash
sudo apt update
sudo apt install git curl python3 build-essential iproute2 libopengl0 libsm6 libice6
git clone --branch v3.22.0 https://github.com/yoslo59/TRELLIS-Studio.git
cd TRELLIS-Studio
bash install-studio.sh --workshop-only --with-hi3d --no-launch
bash start-studio.sh --no-browser
```

Setup asks you to review the Hi3D, DINOv3 and FLUX.2 model terms before
installing the Hi3D component. The included UltraTex weights are limited to
non-commercial use. This path does not install a separate ComfyUI application,
the base TRELLIS.2 CUDA 12.8 toolkit stack or UniRig. Open
[Studio on localhost](http://127.0.0.1:7860). To verify an existing install with
the same prerequisites, run
`bash install-studio.sh --workshop-only --with-hi3d --verify-only`.

| Profile or component | Linux preview status |
| --- | --- |
| Hi3D 1024, Hi3D 1536, Low Poly · Hi3D · 1024 | Textured GLB export tested on an RTX 4070 Ti 12 GB under Ubuntu 24.04 **WSL2**. Native Ubuntu GPU testing is still pending. |
| High Detail · TRELLIS.2 | End-to-end qualification of the native Studio profile on Linux is pending. |
| Direct3D V3 (all four profiles) | Use `--with-direct3d`. Building the voxelizers requires the CUDA 13.0 toolkit, including `nvcc`. Native Linux GPU qualification is pending. [Direct3D Linux requirements](docs/DIRECT3D_V3.md#linux-component) |
| Restored native Pixal3D profiles | Linux qualification is pending. The old `--with-pixal-comfy` flags provision deferred ComfyUI implementations and do not enable these native profiles. [Pixal3D Linux status](docs/NATIVE_PROFILES.md#linux-pixal3d-and-character-part) |
| Game Asset · Pixal3D · Multi-view and Game Asset · TRELLIS.2 · Character Part | Both require the Windows WTiVo binaries to finish the mesh. |
| Animation | Not covered by the Hi3D preview command above. See the [native Linux guide](INSTALLATION.md#linux-native-nvidia) for the separate TRELLIS.2/CUDA 12.8 and UniRig path. |

See the [Linux installation guide](INSTALLATION.md#linux-native-nvidia) and
[Hi3D component guide](docs/COMFY_HI3D.md#linux-source-preview)
for the full prerequisites and troubleshooting.

## What you can do

![Studio showcase with textured characters, an armored van, a building and a radio workstation](docs/screenshots/studio-showcase.jpg)

*Models shown in the Studio’s PBR viewer, including character texture projection and face refinement, and High Detail props and architecture.*

| Workspace | Features |
| --- | --- |
| **Create** | Choose a profile, then load its required images. Generate a clay reference or candidate complementary views where useful, and review them before starting 3D. Preview the cutout and framing, then crop or correct the mask while keeping the original. |
| **Queue** | Schedule batches of up to 30 images. For an active profile, correct a failed job and create a linked retry with its saved references. The original failure remains available for review. |
| **Collection** | Textured and clay card previews, search, category/type/review filters, favourites, tags, notes, nested folders, saved views, multiple selection and restorable trash. |
| **Review** | PBR/clay/normals/wireframe views, camera presets, adjustable lighting, roughness and metallic controls, synchronised before/after comparison, topology/UV/material/dimension diagnostics. |
| **Animate** | UniRig skeleton and skin-weight prediction, post-rig joint editing for compatible humanoids, 84 authored humanoid motions, creature presets and optional local text-to-motion. |
| **Prepare** | Reduce dense meshes to a triangle budget, sculpt selected areas, project reference color, bake game copies, generate LODs, set pivots and collisions, and prepare print copies. |
| **History** | Parent/child lineage, recipes, comments, recoverable checkpoints and restoration as a new card. |
| **Present** | Custom thumbnails, transparent PNGs, downloadable turntables and optional lightweight turntables on individual library cards. |
| **Transfer** | Collection ZIP backup with models, sources, profiles, clips, metadata and prepared resources; optional checkpoints; verified restoration with new IDs. |
| **Automate** | Typed REST API v1, interactive OpenAPI reference and MCP tools over STDIO. Desktop also provides a local Streamable HTTP bridge. |

### Collection previews

In the 3D preview, open **Material** next to **Prepare** to adjust roughness and metallic response. Studio remembers the sliders for each model in this browser. GLB, Blender, Unity and Unreal exports apply the adjustments by default. Check **Use original materials** in Export to use the authored material for that package.

Compare, LOD inspection, Game preparation, Motion workshop and the Refine face 3D view use the same adjustments. Switch on **Original materials** in an inspection to see the source surface.

Move the pointer across a model card to compare its textured and clay renders at the same angle. When the card has keyboard focus, use the left and right arrow keys. Studio saves two WebP images per model revision. It builds missing pairs while compute jobs are idle, using Edge, Chrome or Chromium on the host by default. Hosts without Chromium can opt into [Blender previews](INSTALLATION.md#collection-previews). The card displays its reference image while the renders are pending or unavailable. Opening the model loads the GLB in the 3D viewer. [Browser requirements](docs/WINDOWS_SETUP.md)

In **Present your model**, **Save card turntable** records a compact six-second video for the selected model. A previous recording can be used if it fits the 6 MiB limit. Use the card's play control to watch a saved turntable.

### Try another finish

Choose **Prepare → Refine face** on a textured character before rigging. Check the portrait crop, preview the facial relief and adjust its intensity before saving a copy with the original textures. This optional step runs on demand. [Face refinement and component installation](docs/FACE_REFINEMENT.md)

Refined copies show the saved intensity and provide a shortcut to their source model. If a copy fails, open **Refine face on source** in the queue to try again.

Models saved with the retired **HD Master** profile may still have the full decoded geometry and material volume. Its original working mesh had a default ceiling of 1.2 million triangles. **Remesh** shows the triangle counts of the working model and cached source when available. Choose **HD Reconstruction (768)** on a compatible source to rebuild a cracked surface. Inspect seams, fingers and openings because reconstruction can soften fine geometry.

Open **Prepare → HD Master Finishing** on a model with a 1024 or 1536 cached source to create a linked dense PBR master. Choose **WTiVo 1024** with the external runtime and Blender, or **Studio 768** with the built-in reconstruction. Both methods cap the master at 3 million triangles and default to 4K textures where enabled. Studio unwraps the finished geometry and samples the cached material volume without rerunning generation. Use **Texture Projection** for further color work or **Game Copy from HD** to build a separate low-poly copy. [Workflow and engine details](docs/WTIVO.md)

On a completed model with a saved source, open **Remesh** in the viewer toolbar or **Refinish model** in the card menu.

| Model | Low | Medium (game) | High | Ultra |
| --- | ---: | ---: | ---: | ---: |
| Props and other models | 12,000 | 28,000 | 150,000 | 8,000,000 |
| Humanoids | 6,000 | 14,000 | 100,000 | 8,000,000 |

In **Fixed**, the value is a target. In **Adaptive**, it is a ceiling for the sampled surface tolerance. **Manual** accepts a custom budget and offers Direct simplification or surface rebuilding. Ultra can retain more triangles than the displayed working copy when the decoded master contains them. Large targets can take significantly longer to unwrap and bake.

**Repair holes** reconstructs a linked variant from the saved master and projects the rebuilt surface toward it to retain detail. The budget still applies. With Adaptive, Studio measures the simplification against the rebuilt surface. Review thin parts and fine edges in **Compare**, since the reconstruction can soften them or close a narrow intentional gap.

**Transfer master detail to a normal map** is enabled by default for Medium when Blender is available. It transfers the master’s surface relief into the GLB's tangent-space normal texture while keeping the finished geometry and the original material textures. View the result in **PBR** and use **Compare** to review details. Thin cables, holes and other silhouette details still depend on the finished geometry. The new card is linked to the original and variants run without neural inference.

Use **Prepare → Game Copy from HD** to place protected regions on a compatible static model. Set their radius and priority before creating a reduced copy with newly baked textures. The **Humanoid** profile already prioritizes the face and hands on an upright, front-facing T-pose. Add regions for details such as buckles, cables, handles or grille openings. Regions influence where triangles are spent within the selected budget.

Open **Finishing board** from a model card or from **Prepare**. Queue geometry variants from a saved generation cache or choose **Queue texture refinement** for a compatible textured GLB with a saved cutout. The texture copy keeps the mesh, UVs and texture size. UltraTex requires a 2K atlas. **Compare** shows the results at the same scale and camera angle.

Use **Prepare → Retexture from image** to give an imported static GLB a new appearance.
Choose a new front reference, crop it and create a linked copy. The first version supports
one indexed mesh surface with UV0 and an embedded square 1K, 2K or 4K color atlas; it
creates **2K** albedo and metallic/roughness maps while preserving geometry, UVs,
scene placement and the source normal map. Animated models and multiple surfaces
are outside this workflow. The selected model is always the base, including an
already retextured copy. The tool shows **Compare with base model** for its copies
and **Compare this model with its parent** for an existing retextured version.
Both editions use the installed native UltraTex component and its existing
private, non-commercial evaluation terms. Unseen sides are generated; inspect seams,
material consistency and the back of the model before keeping a result.

The source cache can take hundreds of megabytes per model. Studio stores it once per source and keeps it local to this installation. Collection ZIPs preserve the finished models and recipes. The cache is optional and leaves generation profiles intact.

### Generation profiles

Choose a profile in **Create**. The browser remembers an available profile chosen with **Use at startup**. Otherwise it prefers **High Detail · Hi3D · 1024**, then another ready profile in the current catalogue. REST and MCP require an explicit profile ID for each generation. The catalogue contains twelve built-in profiles across Desktop and Server. Availability depends on installed components and account permissions.

| Generation profile | Required references | Default result |
| --- | --- | --- |
| High Detail · Hi3D · 1024 and High Detail · Hi3D · 1536 | One colour image | Dense surface at the selected geometry resolution, with UVs and UltraTex 2K. |
| Low Poly · Hi3D · 1024 | One colour image | 12,000-triangle target with a normal bake and UltraTex 2K. Requires Blender and administrator access on Server. |
| High Detail · Direct3D V3 and High Detail · Direct3D V3 · Low VRAM | Front colour image and an aligned clay render | 1024 refinement, a 500,000-triangle target and UltraTex 2K. Low VRAM uses a 75,000-token refinement budget. |
| High Detail · Direct3D V3 · Multi-view | Front, subject’s left, back and subject’s right at 90° intervals | Four-view refinement up to 1024, a 500,000-triangle target and UltraTex 2K. |
| Low Poly · Direct3D V3 | Front colour image and an aligned clay render | 20,000-triangle target and an UltraTex 2K base-colour atlas. |
| High Detail · Pixal3D · Multi-view | Front plus one to three side or back images | 1024 geometry, a second detail pass, a two-million-triangle target and UltraTex 2K. |
| Game Asset · Pixal3D · Multi-view | Front plus one to three side or back images | 12,000-triangle target with baked normals and UltraTex 2K. Its WTiVo step requires Windows. |
| High Detail · Pixal3D · Four-view turnaround | Four orthogonal views or one horizontal four-panel sheet | Native Pixal3D 1536 geometry, High Detail finishing, a two-million-triangle target and UltraTex 4K. |
| Game Asset · TRELLIS.2 · Character Part | One isolated head, garment or limb | One textured part for assembly. The head target starts at 4,500 triangles. Its WTiVo step requires Windows. |
| High Detail · TRELLIS.2 | One front image | Native GGUF refinement and a two-million-triangle target, with UltraTex or TRELLIS.2 PBR materials. |

For **High Detail · Direct3D V3**, its **Low VRAM** variant and **Low Poly · Direct3D V3**, supply the colour/clay pair. Load the colour image and choose **Generate clay**, or upload an aligned render. Use **View clay** to check camera, pose, silhouette and small details before adding the 3D job to the queue. [Clay workflow](docs/IMAGE_CLAY.md) · [Example colour image](web/guide-media/reference-colour.webp) · [Matching clay image](web/guide-media/reference-clay.webp)

**High Detail · TRELLIS.2** and the three Pixal3D profiles use native Studio workflows. Hi3D, Direct3D and Character Part use managed ComfyUI operators. The three Pixal3D ComfyUI adaptations are deferred; stored jobs keep the implementation and settings they used. **Open workflow graph** displays the implemented stages as Studio cards. Expand supported cards to edit settings and **Save a copy** to keep a personal recipe. During or after a job, **View generation graph** shows its recorded stages and previews. [Hi3D guide](docs/COMFY_HI3D.md) · [Character Part guide](docs/SPLIT_CHARACTER.md) · [Profile reference](docs/NATIVE_PROFILES.md)

### Generate references where they are needed

![Colour and generated clay references compared in Studio](docs/screenshots/reference-clay-3.22.0.png)

Clay generation reuses the native UltraTex component's installed FLUX.2 Klein Base 9B weights, text encoder and VAE. It keeps the colour source and fills the clay slot. This is an image edit: inspect the result for moved parts, changed openings or altered relief. [Clay reference guide](docs/IMAGE_CLAY.md)

![Studio review of generated left, back and right reference candidates](docs/screenshots/reference-views-review-3.22.0.png)

For Multi-view profiles, **Generate views** creates left, back and right candidates from the original front. Review their angles, pose and asymmetric details; no candidate is selected by default. Choose **Use selected views** to fill only those slots. The front stays unchanged. These inferred views can invent hidden surfaces and do not guarantee consistent 3D geometry. Both tools share the compute queue, allow cancellation and use the existing FLUX model terms. [Generate and review views](docs/IMAGE_VIEWS.md)

Existing native UltraTex installations reuse all three image-editing checkpoints. A Direct3D-only installation shares the FLUX backbone and VAE but uses a different texture text encoder; Setup adds the image tools' pinned Qwen3 Q4 encoder if missing (4.68 GiB). The buttons do not download weights. [Setup and shared assets](docs/WINDOWS_SETUP.md#standalone-generation-profiles)

<a id="texture-methods"></a>
<a id="optional-pixal3d-generation"></a>

### Textures and Pixal3D references

The workflow graph shows the material stages and atlas size for each profile. Direct3D uses UltraTex for base colour. Pixal3D and Character Part also bake metallic and roughness information. Native High Detail offers UltraTex on the finished mesh or TRELLIS.2 PBR. The separately installed **UltraTex · 2K (local preview)** component serves compatible texture-refinement operations. See the component terms for non-commercial evaluation. [Windows Setup](docs/WINDOWS_SETUP.md) · [UltraTex guide](docs/ULTRATEX.md)

For either Pixal3D Multi-view profile, match pose, framing and scale across two to four images. Choose 40° or 90° to match the side views. Left and right are relative to the subject. **Swap sides** exchanges them and the back view corresponds to 180°. For Four-view turnaround, supply all four orthogonal views in front, left, back, right order. Review each preview before generation. [Pixal3D inputs and platform requirements](docs/NATIVE_PROFILES.md)

### Historical models

Older **Game - Default**, **High Detail (Props)**, **High Detail · Characters**, **HD Master**, and standard Pixal3D jobs retain their settings and output in the collection. Open a model’s history to inspect its recipe. For new image generation or another attempt, choose a current profile. Compatible saved personal profiles remain available in **Create**.

The retired standard Pixal3D recipes used 1024 geometry. Early multiview versions used twelve steps in the high-resolution pass, later versions used twenty, and some jobs applied face-photo reprojection after texturing. Their stored recipes identify which settings produced each result. A compatible source cache still supports **HD Master Finishing**, **Detail Refinement** or a game copy. [HD Master Finishing](docs/WTIVO.md#hd-master-finishing) · [Hi3D Detail Refinement](docs/HI3D.md)

### Import and review

Import a compatible self-contained **GLB** of up to 500 MiB and 5 million triangles in either edition. The import retains its original bytes, embedded PBR materials, skins and clips. Desktop can also convert **FBX, OBJ, STL and PLY** through Blender when it is installed. Prepare any required external resources before importing.

Each card identifies static or animated content. Its action menu opens details, history, diagnostics, preparation, comparison, export, a linked version or trash. Use multiple selection to classify, export or remove several models together. The initial workspace leaves every model unselected.

Diagnostics report measured topology, UV presence/collapse, normals, textures, dimensions, bones and clips. These checks support review; they do not certify a final production mesh, physical printability or natural animation.

### Rigging and animation

**Animation Studio** has separate **Humanoids** and **Creatures** workspaces. Browse ready-made motions, generate clips in **My animations**, and review the selected model’s clips in **Added**.

![Animation Studio showing the rigged fox with playable quadruped walk and trot preset cards](docs/screenshots/studio-animation.jpg)

*The creature preset gallery with the Khronos Fox sample.* [Preview asset credits](animations/creature-previews/NOTICE.md)

1. Select a completed model and open **Animation**.
2. Choose **Auto-rig with UniRig** to predict a skeleton and skin weights on a linked copy at the original size, position and orientation. For an upright humanoid that needs alignment or joint hints, choose **Guided rig setup**. Set its orientation, target height and vertical offset, using the fixed **1.70 m reference silhouette** for scale. Choose **Next · place joints**, then position the chin, shoulders, elbows, wrists, groin, knees and ankles. Drag markers or use the arrow keys (Shift for larger steps); disable **Mirror paired markers** for asymmetrical poses. L/R refer to the character's own sides. Confirm only after checking every point. On Windows, UniRig runs in a separate WSL2 environment and produces a linked rigged copy. The native Linux UniRig installation is separate from the Hi3D preview.
3. Inspect the predicted skeleton against the model, including hands, feet, joints and proportions. Auto-rig checks the exported joints and vertex weights. Review any coverage warning in a pose. If Studio cannot identify a humanoid, the rig remains available for export and compatible creature motions.
4. Browse or search the animation cards on the left. Choose **2–5 seconds** and **Add to model**.
5. Add more clips to that **same model and card**. Updating a clip preserves the others. Existing custom clips are retained.
6. Select clips, play or pause and inspect the skeleton. In Desktop or Server, use the motion workshop to trim or resample a clip, blend a loop, or choose in-place or root motion. Motion edits create a checkpoint and update prepared skinned LODs. Server saves through its private account queue without spending generation credits; the current model stays available until the edited set is published.

The initial markers are editable guides, not automatic landmark detection. Manual placement supports upright humanoids in an A-pose or T-pose: frontal positions constrain the predicted skeleton **before skin weights are calculated**, while UniRig retains its predicted depth. Ambiguous skeleton mappings stop with an error rather than ignoring the markers. This step does not rebuild mesh anatomy or add a facial rig. Existing skins can still be retained through the API without new landmarks; editing an already skinned skeleton is a separate workflow.

Choose **Advanced** on the original unrigged humanoid to add forearm twist bones.
Use rigid hands for simple geometry or enable **Articulated fingers** on a character
whose fingers are separated. On a new **Advanced** rig, turn on **Elbow & knee
helpers** to distribute deformation across four extra bones at the joints.
The helpers follow half the bend in Studio's library and generated motions.
Use **Edit rig** to preview the elbow bend and check the result on your mesh.
Auto uses the existing humanoid rigging workflow.

On a completed compatible humanoid, open **Animate → Edit rig** in Desktop or
Server. Select a joint and drag an axis or edit its coordinates in metres. Use
the elbow bend slider and switch between **Original** and **Adjusted** to compare
the deformation at the same angle. **Save rig copy** creates a linked model with
the current skin weights and clips. Use **Export → Blender** to open the refined
rig with its clips in Blender.

Choose **Creature** for an unrigged non-humanoid mesh. Review the predicted skeleton
in the 3D editor, adjust endpoints or edit chains, then calculate skin weights.
Studio suggests **Quadruped walk** when it recognizes four supporting leg chains.
You can also choose **Quadruped trot**. The selected gait is fitted to the
skinned paws on flat ground. The rig stays available if the paw checks leave
the gait unavailable. Studio suggests **Bird flight** when it recognizes two
articulated wings and the bird's forward direction. Flight presets also fit
compatible perched rigs with hanging wings. The deformation check and the earlier stride, serpentine
and wing-flap previews remain selectable.

In **Creatures → Presets**, play animated reference cards for quadrupeds, birds,
serpents, jellyfish, fish, six-legged insects, dragons and centaurs. Select a
compatible rig and choose **Try on my model**. Use the floor grid to check contacts,
then choose **Add to model** to save the clip or **Cancel preview** to discard the trial.
Motion settings include duration, cycle count and intensity where supported.
**Creature swim** also offers wave delay and vertical
travel. Independent tentacle motion depends on the rig bones and skin weights.
Review the saved clip in **Added**.

Compatible imported GLBs use their embedded skeleton. Studio checks the rig
and skin to determine which recipes fit. **Quadruped walk** places the paws in four beats.
**Quadruped trot** alternates diagonal pairs and defaults to four cycles in four
seconds. Both procedural clips carry forward root motion and check the skinned
paw contacts. Accumulate root displacement between repeats for continuous forward
movement in a game engine.
**Bird flight** is a flapping loop in place with a gentle rise and fall. It
defaults to four wingbeats in three seconds and uses the existing wing chains
and skin weights.

The library uses the **free Standard editions** of Quaternius Universal Animation Libraries 1 and 2 under **CC0-1.0**. Entries cover locomotion, crouching, jumping, a ledge climb with root motion, interactions, combat, reactions and emotes. Card previews show each motion on its source mannequin. The retargeter adapts timing, body and finger rotations, and root travel to the fitted rig. Review grips, foot contacts, props and transitions on the target character.

**My animations** saves generated clips as playable cards. **Kimodo** runs on CPU and makes reusable humanoid motions from 2 to 10 seconds. **UniMate** generates an approximately two-second clip at 30 fps for a compatible humanoid, bird, quadruped, four-legged dragon or centaur rig. Its saved motion can be applied to the same rest skeleton. Creature generation is experimental. Check ground contacts, posture and timing in the preview.

Choose **Add to model** to append the saved motion to the selected rig without another generation. **Delete animation** removes a personal card from the library. Clips already added to a model remain in **Added**. On Server, successful generation costs a standard account one credit. Applying a saved motion costs zero credits. [Motion generation guide](docs/MOTION_GENERATION.md)

Foot-contact measurements are estimates. The workshop does not guarantee foot locking or remove every instance of foot sliding. Generated motions do not provide detailed finger animation or guaranteed hand-to-object contacts. Facial animation, automatic gameplay controllers and video-to-motion are not features of this version.

<a id="game-and-printing-preparation"></a>

### Mesh, game and printing preparation

Use **Prepare → Reduce Mesh** to enter a triangle target and create a linked
copy of a dense model. It keeps compatible UVs and embedded maps rather than
baking new textures. Use **Sculpt** to refine compatible static surfaces,
protect areas with a mask and save a separate copy.

| Tool | Source limits and behavior |
| --- | --- |
| **Reduce Mesh** | Up to 16 million triangles and 16 million vertices, 768 MiB; compatible uncompressed static GLB with one indexed triangle surface. |
| **Sculpt** | Up to 2.2 million triangles and 2.2 million vertices, 256 MiB; see the [Sculpt guide](docs/SCULPT_WORKSHOP.md) for mesh requirements. |
| **Texture Projection** | Up to 5 million triangles; requires valid normals and non-repeating UV0 within 0–1. |
| **Game Copy from HD** | Up to 6 million source triangles and 6 million vertices; requires Blender and creates new UVs and a texture bake. |

A reduced copy still has to meet the requirements of the next tool. Triangle
count alone does not establish UV compatibility, watertightness or rig readiness.

**Texture Projection** starts from a completed static GLB. With a cutout
reference, open the camera menu and choose **Auto Align** to estimate the
view and fit the overlay. Review the result and use **Orbit** or paired
guides for precise alignment. Symmetric shapes and differences between
the mesh and the reference can make the angle ambiguous. Presets such as
**Back** are available for straightforward views. Select an area with the
lasso, polygon, rectangle or ellipse. The preview camera determines which
visible surfaces receive the projected base color. Add a second view to cover
another side of the model, and align and mask it independently. Studio blends
overlapping contributions according to their visibility and viewing angle.
The linked copy keeps the source geometry, UVs and other maps.

For a compatible Pixal3D generation with saved camera data, choose
**Use generation views** to project the original prepared views with
Pixel Match. It uses visibility, edge blending and local color matching,
and creates a linked texture copy. On supported single-image TRELLIS.2
generations, Studio can fit the saved reference to the model for projection.
Use the manual editor to load a custom reference, adjust its position and
scale, or review an Auto Align result.

**Game Copy from HD** reduces the selected static HD model, unwraps new UVs,
and bakes base color, roughness, metallic and optional tangent-space normals
from that master. Start with 28,000 triangles for an object or 14,000 for a
frontal T-pose humanoid. Inspect faces, hands, thin parts and materials in
**Compare**. Blender is required for this operation.

**Automatic LODs** create a linked copy containing full-detail LOD 0 and reduced meshes, preserving available UV/material/skin data. Compare silhouettes with synchronised cameras and export the group.

**Game preparation** creates a separate model with a useful pivot, centring, rotation, scale, offsets and box or convex collision. The studio does not overwrite the selected original.

**3D print copy** grounds and sizes a rest-pose mesh, reconstructs overlapping surfaces with Blender's voxel remesher, repairs small boundary loops and writes a dedicated GLB, STL and topology report. Choose height in millimetres and voxel detail. The reconstruction grid is capped at 384 samples on the longest axis. This can soften small features. Check wall thickness, supports, tolerances, disconnected shells and stability in your slicer.

### Export

![Export dialog for Rook with the Unity destination and character preflight selected](docs/screenshots/export.jpg)

| Destination | Contents | Convention |
| --- | --- | --- |
| **Portable GLB** | Self-contained geometry, selected PBR materials, rig and embedded clips | Metres, Y up |
| **Blender** | Editable packed `.blend`, GLB and material maps | Metres, Z up |
| **Unity** | Animated FBX, PBR maps, optional Editor importer; prepared LOD/collision resources | Metres, Y up |
| **Unreal Engine** | Animated FBX, ORM maps and DirectX normal maps | Centimetres, Z up |
| **3D printing** | Dedicated STL and topology report; create a print copy first | Millimetres, Z up |
| **Unity terrain** | Heightmap, terrain textures and Editor importer from a procedural Terrain card | Metres, Y up |

Exports run as separate cancellable jobs and provide downloadable ZIPs. Engine packages accept up to 50 completed models. A collection backup accepts up to 500 models.

For Unity, merge the exported common `Editor` folder into your project, then choose **Tools → TRELLIS Studio → Configure exported models**. It configures materials, Generic animation/avatar settings and, for prepared copies, a prefab with LODGroup and collisions. Skinned LODs follow LOD 0's bones. Humanoid avatar mapping, controllers and gameplay remain project-specific. Unreal imports still require checking material assignment and normal settings.

In Export, choose **Check model** to measure the asset against editable budgets for its destination and intended use. The report distinguishes checks from the review decision; topology diagnostics can show open and non-manifold edges on a static model. Exported reports identify the GLB measured during preflight by its SHA-256 hash.

To update a Unity asset, extract the new package **outside** `Assets`, select the existing model folder in Unity and choose **Tools → TRELLIS Studio → Preview model update**. Point it to the incoming `studio-export.json`. Review the changes and select the files to update. The importer checks that existing object references still resolve and leaves your materials and prefab edits in place. If the mesh was re-UV-mapped, include its matching textures. Existing projects can install the updated Editor helper without replacing their assets.

## API and agents

The header's **API & MCP** icon opens the developer workspace. Desktop uses
loopback for the API and Streamable HTTP bridge.

For image generation, list available profiles with `GET /api/v1/profiles` (REST) or `list_profiles` (MCP). Pass the chosen `profile_id` to the REST generation endpoint, or `recipe.profile_id` to the MCP generation tool. For paired Direct3D inputs, upload the colour and clay images separately and supply `upload_id` and `clay_upload_id`. [Generation endpoints and reference roles](docs/API.md#generation-profiles-and-reference-uploads) · [MCP guide](docs/MCP.md)

| Service | Windows Setup default | Source installation default |
| --- | --- | --- |
| Studio | `http://127.0.0.1:7870/` | `http://127.0.0.1:7860/` |
| Developer workspace | `http://127.0.0.1:7870/developers` | `http://127.0.0.1:7860/developers` |
| Interactive API reference | `http://127.0.0.1:7870/api/docs` | `http://127.0.0.1:7860/api/docs` |
| OpenAPI | `http://127.0.0.1:7870/api/openapi.json` | `http://127.0.0.1:7860/api/openapi.json` |
| REST v1 | `http://127.0.0.1:7870/api/v1` | `http://127.0.0.1:7860/api/v1` |
| MCP Streamable HTTP | `http://127.0.0.1:7871/mcp` | `http://127.0.0.1:7861/mcp` |

Documentation JavaScript/CSS is served locally. The launcher starts the API and HTTP MCP bridge together. STDIO clients launch `.mcp-venv/Scripts/python.exe` on Windows or `.mcp-venv/bin/python` on Linux, with `trellis_mcp.py` as the script argument. Use absolute paths. See the [MCP guide](docs/MCP.md) for Codex registration, client JSON and connection details, and the [REST guide](docs/API.md) for uploads, recipes, async jobs, preparation and downloads.

The MCP tools cover library search, import/generation, queue control, classification, collections, history, diagnostics, LOD/game/print copies, rigging, animations, export and restorable trash. Long operations return job IDs; agents poll progress. Client approval settings remain controlled by the host agent application.

For remote access, use the authenticated **Server** edition with your configured HTTPS origin and a personal API key. Configure the client's STDIO bridge with `TRELLIS_API_URL` for the Server origin and `TRELLIS_API_TOKEN` for the key. The Desktop HTTP MCP bridge stays on loopback. [Server client setup](docs/SERVER.md#connect-a-script-or-mcp-client) · [Security](SECURITY.md)

## Local files and updates

| Location | Purpose |
| --- | --- |
| `outputs/`, `trash/` | Your library, sources, derivatives and recoverable deleted items |
| `config/` | Personal profiles, workspace/queue state and runtime settings |
| `config/studio-state/generated-animations/` | Desktop's default persistent motion library; Server keeps a separate library within each account's workspace |
| `exports/`, `logs/` | Prepared export packages and local service logs |
| `models/`, `UniRig/models/`, `engine/MODELS/` | Downloaded weights |
| `engine/`, `UniRig/source/`, `runtime/unimate/` | Pinned third-party engines downloaded during setup |
| `.venv/`, `.mcp-venv/`, `.tools/`, `.downloads/`, `node_modules/` | Private environments, tools and caches |

These locations are excluded from Git. This repository contains application code, necessary runtime adapters/patches, install manifests, public documentation, license notices and demonstration screenshots. It contains no personal models.
Back up your collection before upgrading. For an existing Windows installation, let active jobs finish, close Studio from the tray and rerun Setup in the same installation folder. Review the selected profiles. Setup keeps your collection, saved recipes and installed weights, including weights for deselected profiles. Keep the application at its installed path because moving Python virtual environments requires recreating them. [Windows update guide](docs/WINDOWS_SETUP.md) · [Source update guide](INSTALLATION.md#updating-and-uninstalling)

## Credits and licenses

Studio's original code is released under the **[MIT License](LICENSE)** by **[yoslo59](https://github.com/yoslo59)**. Third-party code, weights, animation sources and tools retain their own licenses; installing this application does not relicense them.

Thanks to **an80sPWNstar** for the native Linux installer, multi-GPU UniRig support and optional CUDA 13 profile, and to **The-Apeiron-Project** for reducing memory use in the legacy 1024 generation profile. [Linux installer](https://github.com/yoslo59/TRELLIS-Studio/pull/35) · [UniRig GPU selection](https://github.com/yoslo59/TRELLIS-Studio/pull/36) · [Linux CUDA 13 profile](https://github.com/yoslo59/TRELLIS-Studio/pull/43) · [1024 memory optimization](https://github.com/yoslo59/TRELLIS-Studio/pull/39)

| Project / authors | Role | License / source |
| --- | --- | --- |
| [Microsoft TRELLIS.2](https://github.com/microsoft/TRELLIS.2) | Image-to-3D engine and pretrained assets | MIT; [model card](https://huggingface.co/microsoft/TRELLIS.2-4B) |
| [Igor Aherne's Windows port](https://github.com/IgorAherne/TRELLIS.2-stableprojectorz), [andrakis fork](https://github.com/andrakis/TRELLIS.2-stableprojectorz) | Validated Windows/low-VRAM runtime and compatibility work | MIT; pinned revision in the installer manifest |
| [UniRig · VAST AI Research / Tripo / Tsinghua](https://github.com/VAST-AI-Research/UniRig) | Skeleton and skin-weight prediction | MIT code; [MIT model card](https://huggingface.co/VAST-AI/UniRig) |
| [UniMate](https://github.com/Friedrich-M/UniMate) | Optional text-to-motion on compatible humanoid and creature rigs | MIT code, [CC BY-NC 4.0 checkpoint](https://huggingface.co/Linzhan/UniMate) |
| [Meta DINOv3](https://github.com/facebookresearch/dinov3) | Image conditioning | **Custom DINOv3 License**, with use conditions; [terms](licenses/DINOv3-LICENSE.md) |
| [Quaternius](https://quaternius.com/) | Authored animation sources and demonstration mannequin | CC0-1.0; [UAL 1](https://quaternius.com/packs/universalanimationlibrary.html), [UAL 2](https://quaternius.com/packs/universalanimationlibrary2.html) |
| [Blender](https://github.com/blender/blender) | Import/export, preparation, rig/animation authoring | GPL; [licensing](https://developer.blender.org/docs/license/) |
| [PyTorch](https://github.com/pytorch/pytorch) | Tensor/CUDA inference | BSD-3-Clause and dependency notices |
| [Three.js](https://github.com/mrdoob/three.js) | Interactive browser viewer | MIT |
| [FastAPI](https://github.com/fastapi/fastapi), [Uvicorn](https://github.com/Kludex/uvicorn) | Local HTTP services | MIT / BSD-3-Clause |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Agent bridge | MIT |

The complete [third-party credits and license notes](THIRD_PARTY_NOTICES.md) cover mesh/CUDA libraries, the Python/web stack, background removal, installation tools and animation provenance. Model-use rights and rights to an input image remain separate from the MIT license on Studio itself. There is no blanket claim that every dependency or generated asset is unrestricted for every use.

## Support and contributing

TRELLIS Studio is free to use. Sponsorship helps keep it free and funds ongoing development and test hardware. Access to more GPUs would let me verify the Windows installer, measure VRAM use during generation, and reproduce hardware-specific issues reported by users.

[Sponsor TRELLIS Studio on GitHub](https://github.com/sponsors/yoslo59) with a one-time or monthly contribution.

Use [GitHub Issues](https://github.com/yoslo59/TRELLIS-Studio/issues) for reproducible problems. Include your Windows version or Linux distribution, GPU/VRAM, driver, installer stage, relevant dependency versions and a redacted error excerpt. Avoid uploading tokens, personal files, the full library or unredacted configuration/logs. A minimal model can help only when you have the right to share it.

Documentation improvements and focused fixes are welcome. Follow the contribution guide for local checks and reproducible pull requests, and read the code of conduct before participating. [Contributing guide](https://github.com/yoslo59/TRELLIS-Studio/blob/main/CONTRIBUTING.md) · [Code of conduct](https://github.com/yoslo59/TRELLIS-Studio/blob/main/CODE_OF_CONDUCT.md)

Follow the security policy when reporting vulnerabilities. [Security policy](SECURITY.md)
