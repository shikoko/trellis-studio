# Game Asset · TRELLIS.2 · Character Part

Select **Game Asset · TRELLIS.2 · Character Part** in Create and upload a front view of one isolated head, garment or limb. Keep its silhouette, including any collar, cuff or hair intended to cover the seam. Each job produces one textured GLB. Set the height to the size of that part in metres, then check its fit against the body in Blender.

To fit a separate head in Studio, leave a short section of neck below the jaw. Open the full body in [Character Workshop](CHARACTER_WORKSHOP.md), select the head and position both neck cuts. The workshop can also generate hands and make a lighter copy of the saved master. The head can come from any compatible static model in the same library.

Studio runs the TRELLIS.2 branch of PixelArtistry workflow 08 with ComfyUI 0.45.4. BiRefNet and Image Crop to Mask prepare the reference. The three KSampler nodes generate the structure and shape, with the last cascade set to 1024. Quad Reconstruct and WTiVo use 1024 grids. LODTailor first prepares the high-poly donor and then reduces the piece. PEC unwraps the low mesh, Bake Forger bakes its normal map and the texture-safe weld preserves its seams. UltraTex generates 12 albedo views and 6 metallic/roughness views at 1024 and bakes a 2048 atlas. Studio publishes the finished textured GLB. [Pinned 08 graph](https://github.com/pixelartistry/PixelArtistry-Split-Character/blob/422748f89fbe3c77a024c9599e750fdda43508d3/workflows/PixelArtistry_08_Part_to_LowPoly_TRELLIS2_UltraTex.json)

The name makes the actual shape engine explicit: **Game Asset · TRELLIS.2 · Character Part** keeps the ID `game_asset_character_part` and its existing settings. It is a ComfyUI workflow, distinct from the restored native **Game Asset · Pixal3D · Multi-view**. It takes one prepared part image and has no clay or generated-view slots. [All profile inputs](NATIVE_PROFILES.md)

Both Windows editions use the Hi3D ComfyUI runtime with Blender and the Game Asset geometry component. The published WTiVo and Quad Reconstruct nodes run their original operators in a Python 3.12 process with their compatible CUDA extensions. ComfyUI runs the remaining graph in its Python 3.11 environment. The processes exchange the decoded mesh, foreground reference, welded GLB and prompt conditioning in job-private files. Existing TRELLIS.2, BiRefNet, DINO and UltraTex weights come from the usual Studio model directories. [Studio recipe](../comfy_workflows/split-character-08.json)

On Linux, workflow 08 awaits a native WTiVo build. The published WTiVo package includes Python extensions and libraries for Windows, and its CMake manifest refers to native sources absent from the repository. The independent CuMesh Quad reconstruction stage has Linux binaries. [Linux component coverage](NATIVE_PROFILES.md#linux-pixal3d-and-character-part)

The graph displays the dependencies of the selected TRELLIS.2 branch. Studio resolves the author's enabled geometry switches and connects the image and mask directly through the preview widgets. Runtime bindings supply the uploaded image, Blender, temporary cache and output location. Intermediate save buttons from the standalone workflow are omitted. Studio captures the cropped reference, decoded and reduced geometry, UV checker, baked normals, aligned reference, generated texture views and final color atlas from their respective stage outputs. The original source SHA-256 is `b2544827078bdeb7025ab0c6ed5f5d02c54490be95905f2b11f3c7c1de79d07b`.

The default 4,500-triangle target is the head setting saved in workflow 08. For a different part, edit the game-mesh LODTailor target in the graph and save a personal recipe. The upstream example uses these settings.

| Subject | Target triangles | Relative voxel size on the low mesh | Upsample / QuadDC / WTiVo grids |
| --- | ---: | ---: | ---: |
| Head | 4,500 | 0.005 | 1024 |
| Clothing | 2,000 | 0.005 | 1024 |
| One arm or lower leg | 2,200 | 0.005 | 1024 |
| Full body | 9,000 | 0.0015 | 1536 |

These are reduction targets. Separate generation gives each part its own texture atlas and scale. The total triangle count, material count and draw calls depend on the parts retained after assembly.

PixelArtistry publishes the workflow under MIT and supplies the example character images for trying it. The upstream MIT notice is included with the Studio recipes. Its UltraTex component uses FLUX.2 Klein 9B. The bundled agreement covers non-commercial, non-production model use and sets separate terms for generated outputs in section 2(d). [Workflow licence and example images](https://github.com/pixelartistry/PixelArtistry-Split-Character/blob/422748f89fbe3c77a024c9599e750fdda43508d3/README.md#license) · [Bundled FLUX terms](../licenses/FLUX.2-klein-base-9B-LICENSE.md)

## Preparing the images

Workflow 07 edits one supplied crop into an isolated frontal view. Workflow 07b loads a single full character and applies five edits for the body, head, garment, arm and leg. Four fixed rectangles select the limbs, head and garment of the example cyclops. Each crop and text instruction needs adjustment for another character. The body edit uses the whole image. Both graphs run 25 Euler sampling steps and save PNGs. The 3D profile accepts these PNGs or part images prepared by an artist. [Upstream graphs](https://github.com/pixelartistry/PixelArtistry-Split-Character/tree/422748f89fbe3c77a024c9599e750fdda43508d3/workflows)

Those two image editors require the Qwen Image 2.1 diffusion checkpoint, Qwen3-VL text encoder and Qwen Image VAE. Their three published files total 17.28 GB. The Qwen research license covers research or evaluation and calls for a separate license for commercial use. These weights are optional external image-preparation dependencies. The Studio profile starts with a prepared PNG and uses its existing TRELLIS.2 and UltraTex components. [Model files](https://huggingface.co/Comfy-Org/Qwen-Image-2.1/tree/aacf31a6d48e707f352ecba714cee0680da3479b) · [Qwen research license](https://huggingface.co/Qwen/Qwen-Image-2.1/blob/main/LICENSE)

## Assembling the GLBs

Use the full-body image and a front orthographic camera to align each attachment. Match scale and orientation, remove overlapping geometry, close exposed openings and place seams inside collars or clothing. Mirror limbs only when their shape and material suit both sides. Inspect seams from behind and in profile. The upstream method uses Blender for these artist decisions. Rigging, skin weights and engine-specific performance checks follow assembly. [Upstream assembly example](https://github.com/pixelartistry/PixelArtistry-Split-Character/blob/422748f89fbe3c77a024c9599e750fdda43508d3/README.md#3-assemble-in-blender)

## Historical native head result

The previous native Studio adaptation reconstructed the published cyclops head on a Windows RTX 4070 Ti with 12 GB of VRAM. TRELLIS.2 decoded 18,031,684 triangles. Finishing resumed from that saved surface and its foreground mask after correcting the isolated test configuration. The final GLB has 4,353 triangles, UVs and three embedded 2048 × 2048 maps for base color, metallic/roughness and normals. The graph produced 13 previews across eight stages. The eye, forehead scar, tusks and beard remain visible in the textured front render. The iris appears paler and the low-poly beard groups individual strands into larger shapes. The 27.79 MB GLB includes a 21.71 MB baked normal PNG. This test covered a single static head. [Upstream test input](https://github.com/pixelartistry/PixelArtistry-Split-Character/blob/422748f89fbe3c77a024c9599e750fdda43508d3/examples/parts/head.png)

The ComfyUI 08 profile awaits its first player run. The figures and visual observations above describe the earlier native execution.
