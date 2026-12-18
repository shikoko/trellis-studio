# Character Workshop

**Prepare → Character Workshop** builds a new character from models already in the current Studio library. It can replace the head, either hand or both hands. The saved high-detail master and each lighter version are separate records.

This is an experimental preparation tool for static characters. It runs locally on Desktop and in the administrator's own library on Server. Blender must be available on the host. The optional [ReQuad extension](REQUAD.md) can be configured on Desktop or enabled by a Server administrator under **Administration → Extensions**. You can use QuadriFlow without installing that extension. The workshop uses CPU and system memory for fitting, remeshing and baking.

## Set up the parts

1. Choose a completed, upright full body in **My models**. Start with a front-facing A or T pose with separated wrists. Use **Prepare** to correct orientation first if necessary. Left and right refer to the character's own sides.
2. Open **Prepare → Character Workshop** and verify **Source height**. The editor uses metres for the body, percentages of the original body height for part sizes and millimetres for placement. The final height can change when you replace the head.
3. Choose a separately generated head under **Replacement**. Include a short section of neck below the jaw. Studio estimates proportions and the two cut positions from the geometry. Inspect the eyes, neck and shoulders from the front and side.
4. Choose **Set up both hands** or replace one side. Each generated hand has a continuous palm, five fingers, textured creases and a single wrist opening. Adjust size, finger length, thumb, spread, curl, thickness and wrist shape. Match finger settings across the two hands or mirror the entire placement for a symmetric pose.

The automatic fit assumes a humanoid standing upright, facing +Z with +Y up in glTF. A rotated character, an unusual head shape, hair covering the shoulders, a hand touching the hip or a long loose sleeve can require manual placement. A closed contour around each intended cut is essential. For a character with different anatomy, leave unrelated parts untouched.

## Place and inspect the cuts

The original height assigned to a separate head does not have to match the body. Studio normalizes it and shows **Head before cut** in centimetres, including the portion of neck that will be removed. **Auto fit** uses the original chin when it can identify a clear jawline on both meshes and an unusually high replacement chin. It checks for a widening collar before lowering the cut. For a saved project, click **Auto fit** to apply the new estimate. The two **Neck length** buttons move the head by 5 mm and both cut planes by half that distance. Check the profile and final height after each adjustment.

- **Head & neck** separates the head transform, the blue body cut and the amber head cut. Scale the head around its base. Leave a small positive gap between the two cut contours to make room for the transition.
- In **Wrist cut**, place the ring across a continuous part of the arm or cuff. In **Hand shape**, check the new palm and thumb from multiple angles. The hand can rotate and translate relative to its cut.
- Use **Pick cut on model** to slide a plane through a selected point. Move and rotate handles in the viewport. Adjust the radius, oval depth and reach to cover the unwanted section. **F** frames the selection. **Orbit only** hides the manipulator.
- **Source** shows the original body. **Cuts** highlights the removal volumes in red. **Fit** displays the parts before welding. Inspect the front, back and profile in textured, clay or wireframe mode. The fit preview is approximate. Connected-component selection, contour adjustment, clipping, smoothing and final shading are evaluated during the build.
- In **Skin & seams**, use **Protect** to mark a small area in purple. **Erase** removes marks. A mark excludes the corresponding surface from the cut and color correction. Shared UVs can protect additional pixels. A mark that interrupts a contour can prevent a join. Use **Undo** or move the cut if this happens.
- **Find an intact cut within 6 mm** tries nearby planes when the exact contour fails. Disable it for exact placement. **Remove small cut fragments** only targets separated pieces near secondary contours. Inspect hair tips and clothing in the result.

## Match the skin

**Auto** samples the cheeks on the independent head and the original face. It also checks the skin just below the neck cut. When those samples agree, the retained throat provides the body color. The head is the preferred reference. Choose **Pick body** and **Pick head** for makeup, stylized or unusual skin tones, a mask, facial hair or difficult lighting. Sample comparable, evenly lit patches. Choose a custom tint for the hands or use it as the reference for the other parts.

The worker compares color and brightness against each sample, limits the correction and blends colors along the new geometry. **Tolerance** controls which pixels can change. **Match** controls the strength. **Seam blend** controls local smoothing of the sampled edge colors. Skin roughness can follow the same mask on an existing material map. **No correction** leaves the original areas alone and uses the selected color for new hands. Protect eyes, eyebrows, lips and similar-colored clothing if needed. The editor previews the tint. Check the actual result under several lighting angles.

For a strong yellow or orange cast, try **Reduce warmth**. This optional control affects the skin on the reference itself and the target tint for the other parts. It starts at zero. It has no effect on a custom reference or when correction is off.

If a side of the neck or arm has a different hue, increase **Even out body**. This reduces local chromatic variation on the selected body areas while retaining the original shading. It starts at zero. Keep it low on body paint and protect any similar fabrics.

**Limit body tint to neck and arms** looks for connected skin around the cuts in dense body meshes. Clear this option to match similar colors across the body. A manual sample changes the reference estimate. It does not turn off the spatial limit. Protect fabric and hair of a similar color, especially on coarse meshes or overlapping UVs.

**Repair isolated specks** can replace isolated dark texels surrounded by skin. For small triangles mapped entirely to the texture origin, it can also borrow a sample across a shared edge of the same material. Leave it off to preserve small painted marks. The viewport estimates the tint. The full masks, texture repairs and roughness maps are calculated during the build.

## Build and optimize

Select **Build master HD**. Studio copies the source files after checking their fingerprints. It clips and joins the surfaces in a private working directory and uses background Blender for the editable scene and GLB. The result appears as a child of the original body. Check the neck and both wrists before reducing it. The saved report lists the checked edges, gap and any automatic shift. A closed transition can coexist with holes or intersecting surfaces elsewhere in the original meshes.

Select the saved master and return to **Character Workshop → Retopology**. Retopology always uses the selected saved model. To include unsaved placement changes, build a new master first.

| Engine | Useful for | What to check |
| --- | --- | --- |
| Adaptive | Fast triangle reduction with weighted regions and the option to retain UVs | Existing geometric defects can survive. Detail priorities and protection can increase the final count. |
| QuadriFlow | A new predominantly quad surface with a higher sampling rate near the head | Close objects can fuse. Volumetric preparation can soften fine strands or remove thin shells. |
| ReQuad Organic | Optional quad solver with painted density | Configure the verified extension separately. The maximum target is 200,000 triangles. |

- Choose a triangle budget from 15k to 300k with the presets, or enter a custom target. Each engine produces an approximate count. A quad usually produces two triangles in glTF. A high quad percentage alone does not establish suitable deformation loops.
- **Protect generated fingers** reuses the known finger cages when possible. Allow at least 61,000 target triangles for two Workshop hands on a quad solver. Smaller budgets soften the protection. Check spacing between fingers after any reduction.
- **Recover fine head strands** is an experimental option for quad copies with at least 80,000 target triangles. It looks for narrow, elongated features of a Workshop head that the working volume has lost. It can add up to 24 separate closed strands within an extra 5% of the target budget. The strands follow measured cross sections of the donor and end near the supporting surface. They have independent topology. Inspect the roots, color and rig weights carefully. Hair, jewelry and thin accessories can look alike to the detector.
- **Reproject** controls bounded movement towards the HD surface. Quad copies use fresh UVs. Adaptive can retain the original materials or bake a new set.
- **Separate portrait and hand atlases** allows up to three material sets with base color, roughness, metallic and tangent normal maps. The portrait uses up to 4096 px and the generated hands up to 2048 px. A shared atlas reduces storage and draw calls. Start at 2K and inspect the result before increasing the size. 8K requires substantially more system memory.
- Each new atlas is checked for multiple faces sharing a pixel center. Studio retries with smaller projection angles and can move a few folded cells to separate UV islands. The saved report gives the extra pixel hits before and after the check. Subpixel folds, texture filtering across borders and errors in ray projection can still affect the result.
- The report shows the number of faces and quads, boundary edges, solver corrections and transfer coverage. Coverage measures successful ray hits inside exported UVs. A hit can still sample a neighboring surface. Inspect eyelids, ears, hair, cuffs and fingertips closely. Contacts count intersections between triangles without a shared vertex in the reported region. Check the whole model before animation.
- The copy report samples surface distances in both directions. The outline check compares the actual GLBs from eight independent orthographic angles, 22.5° apart. The overlap score divides shared pixels by the union. For a labeled head, front depth differences include hair and use only pixels visible in both versions. These checks cannot assess expression, skin tone or animation. The outline check may be skipped for overly dense projections. Blender peak memory is sampled during processing.

Use **Compare with source** on a saved result to compare models. When the saved master is present, **Inspect region…** brings both cameras to the same face, neck, wrist or hand. Rotate either view to inspect a seam. **Frame both** returns to the full character. Enable **Wireframe** in Studio on a quad copy to inspect the native edges. GLB is triangulated for interchange. Keep the native Blender files and local receipts to retain editable quads through supported Blender exports. Use the existing **Animate** tools on a checked copy for rigging and animation. Facial shape keys, expressions and lip sync are outside this workflow.

On a master with Workshop hands or a quad copy retaining their cages, Studio can identify the generated sides for the existing humanoid animation tools. When five complete digit chains are available, rotations follow the local palm frame. Extra curl is deliberately limited because these hands have a curved rest pose. Check the fingers in close-up for grips and inspect contact with clothing. A closed source fist can remain partly open. Motion transfer does not solve collisions.

## Save, resume and troubleshoot

The editor keeps a browser draft per source revision. **Save project** downloads the settings and source identifiers. **Open saved project** requires the same source models in the same library. **Reopen saved settings** on a result uses the stored recipe and its parent. Keep both original models. No source GLB is embedded in a project file. The shortcut `/?model=<id>&workspace=character` opens the editor for an eligible model. Add `&resume=1` on a Workshop result to reopen its settings directly. Opening a recipe leaves an existing browser draft intact until you edit the project.

- Supply embedded, unrigged GLBs without animations, instancing or morph targets. Use triangle primitives, applied texture transforms and the first UV set. The per-file limit is 640 MiB and the combined source budget is 8 million triangles.
- For a broken or multiple contour, narrow the selection or move the ring away from hair, seams, layers and fingers. For crossing cuts, align the ring normals and increase the gap. If a digit touches another, reduce girth or curl and increase spread.
- Close other memory-heavy calculations before remeshing large models. Use a smaller atlas or Adaptive with existing UVs if memory is tight. A failed operation leaves the originals available.
- Inspect the [REST contract](API.md) and [MCP tools](MCP.md) for batch use.

## Local qualification

Run `python -B tests/character_workshop.py` and `node tests/character_workshop.mjs` with the Studio dependencies installed. Add `--blender` for the CPU assembly, adaptive copy and atlas checks. Add `--quadriflow` or `--requad` for an editable quad round trip. The latter requires a configured extension. The `--server` switch tests authentication, the queue, isolation and cancellation in a temporary local workspace.
