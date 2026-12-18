# TRELLIS Studio 3.23.0

Start with a full-body model, fit a separately generated head, then make a lighter copy for animation. **Character Workshop** keeps the original meshes, the detailed master and each optimized copy available for comparison. This release also adds one-click UniRig setup, editable ReQuad topology and a Workshop preview for Apple silicon.

## Fit a head and hands in the 3D view

Select a completed, upright body in **My models → Prepare → Character Workshop**. Choose an independent head from the same library. Studio scales it to the body and uses the original jawline to correct an unusually long neck when it can identify both chins. Use the blue and amber rings to adjust the two cuts. The neck controls move the head in 5 mm steps while keeping the gap between the cuts stable.

![Character Workshop showing the replacement head, the two cut planes and the neck controls](screenshots/character-workshop-3.23.0.png)

*The fit preview shows the space that Blender will bridge. Check the profile, especially near hair, a beard or a high collar.*

Keep the existing hands or replace either wrist independently. Mirror placement or match finger settings across the two hands. Adjust the palms, wrists, thumbs, finger lengths, curl and spread. Inspect the removal volumes and mark areas to protect before building.

![Wrist placement and controls for a generated hand in Character Workshop](screenshots/character-hands-3.23.0.png)

*This preview explores replacement hands. The saved master shown below keeps the original hands.*

In **Skin & seams**, sample the head and body or choose a custom tint. Adjust the match, warmth, roughness and seam blending. Optional cleanup targets isolated dark specks and uneven skin colour. Check nearby clothing and deliberate skin markings before applying it.

**Build master HD** creates a linked GLB and editable Blender scene. Reopen saved settings from the result or save the project locally. Projects reference the original library models by identity and fingerprint. Keep those sources available. The [Character Workshop guide](CHARACTER_WORKSHOP.md) covers placement, limits and recovery.

## Make lighter copies and inspect the result

Choose **Retopology** on a saved model. Adaptive can retain source UVs. QuadriFlow and optional ReQuad Organic build a new surface. Set a triangle budget and choose how much detail to keep around the face, hands and joints. Generated fingers can retain their loops where the budget allows. Fine head strand recovery is experimental.

![A saved high-detail master with ReQuad Organic selected and a target of 150,000 triangles](screenshots/character-retopology-3.23.0.png)

*The viewport shows the saved master. The right panel shows the requested settings for a new copy. Final counts depend on the geometry.*

- Reproject detail from the master and bake base colour, roughness, metallic and tangent normals. Separate portrait and hand atlases are optional.
- Inspect cut contours, mesh contacts, UV overlaps, texture transfer coverage and silhouette overlap across eight views when available. Compare the source and result with synchronized cameras focused on the face, neck, wrists or hands.
- **Prepare → ReQuad** also works independently on static models. Set a quad budget, optionally remove a duplicate inner shell and inspect the native edges in Wireframe. Blender exports retain editable topology while GLB uses triangles. Restoration handles cases where Blender drops identical triangles or wire tips.

**Availability.** Character Workshop is experimental and needs Blender on the host. Start with unrigged meshes without clips or shape keys. On Server, Character Workshop and ReQuad are restricted to administrators in their own libraries. ReQuad 0.11.3 is a separate download. Server starts with the extension disabled. A host operator provides the verified archive and an administrator enables it under **Administration → Extensions**. See [ReQuad installation and limits](REQUAD.md).

## Rigging and animation

- **Animate → Auto-rig with UniRig** predicts bones and skin weights on a linked copy while keeping the source placement, orientation and scale. The action checks UniRig and Blender availability. Guided setup remains available for reorientation and joint markers.
- Studio checks the exported hierarchy, aligned skeleton preview, vertex weights and joint indices. Weak coverage can produce a warning on a usable rig. A conservative fallback recognizes some stylized bipeds. Unmatched automatic rigs remain exportable with standard humanoid motions disabled.
- Older UniRig jobs without a saved humanoid mapping can still add animation. Blender can infer the mapping on the first motion. Animation transfer now tolerates small deviations from unit joint scale.
- Advanced rigging improves narrow and offset A-poses, keeps verified landmark roles through skinning and refines finger weights and optional elbow and knee helpers. Compatible rigs can transfer weights onto Workshop fingers.

Inspect an actual motion before export. Automatic topology and successful rig checks cannot guarantee good deformation. Facial expressions and lip sync remain outside Character Workshop.

## Apple silicon, Collection and automation

- **Apple silicon Workshop preview.** The macOS source installer supports a native arm64 Workshop with Blender and Chromium discovery, an optional Dock launcher and a shortcut to import the latest GLB. The shortcut now recognizes mixed-case extensions and ignores hidden files. The restart hint points to the macOS Workshop launcher.
- **Optional CPU rigging on Apple silicon.** [Set up the isolated UniRig runtime](UNIRIG_MAC.md) for local skeleton and skin prediction with Blender export. The macOS Workshop path does not install CUDA image-to-3D generation.
- **Collection previews.** Hosts without a suitable Chromium browser can set `TRELLIS_PREVIEW_RENDERER=blender` and restart Studio. Blender 5.2 LTS renders missing textured and clay cards on the CPU. The default browser renderer and existing cached pairs are unchanged.
- **Integrations.** [REST](API.md) and [MCP](MCP.md) expose character preparation and support `{"automatic":true}` for one-click UniRig. Use that option on its own with an unskinned source. Server jobs follow workspace access controls and queue limits.
- **Documentation.** The README now includes the *One Image* workflow film, its YouTube link and an updated Studio interface preview.

## Contributors

Thank you to [@giers10](https://github.com/giers10) for six contributions in this release.

- [#85](https://github.com/yoslo59/TRELLIS-Studio/pull/85) preserves Blender joint rotations across near-unit scale drift.
- [#86](https://github.com/yoslo59/TRELLIS-Studio/pull/86) brings the Workshop preview to Apple silicon.
- [#87](https://github.com/yoslo59/TRELLIS-Studio/pull/87) adds the optional macOS CPU worker for UniRig.
- [#88](https://github.com/yoslo59/TRELLIS-Studio/pull/88) adds ReQuad preparation, native topology restoration and Blender export.
- [#89](https://github.com/yoslo59/TRELLIS-Studio/pull/89) adds automatic UniRig setup, export checks and compatibility fixes.
- [#91](https://github.com/yoslo59/TRELLIS-Studio/pull/91) adds Blender CPU rendering for Collection thumbnails.

[@yoslo59](https://github.com/yoslo59) developed Character Workshop and the Server integration, improved [Advanced rigging](https://github.com/yoslo59/TRELLIS-Studio/pull/90), fixed the [Workshop import and restart flow](https://github.com/yoslo59/TRELLIS-Studio/pull/93) and updated the workflow showcase. Thanks also to the [ReQuad project](https://github.com/mlstr0m/requad) for the optional external solver.

## Install or upgrade

Use **TRELLIS-Studio-3.23.0-Setup-x64.exe** for Windows Desktop or Server. Verify the unsigned installer against **SHA256SUMS.txt** before running it. Select the components you need. Existing libraries and model files are retained during an upgrade. Blender, ReQuad and model weights are separate from the installer. See the [Windows setup guide](WINDOWS_SETUP.md).

[All changes since 3.22.0](https://github.com/yoslo59/TRELLIS-Studio/compare/v3.22.0...v3.23.0)
