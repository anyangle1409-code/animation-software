# Review 03 | Twelve movement previews

The 06, 09 and 11 clips preserve the second upper-body movement trial. All previews use 30 frames per second and two three-second cycles. For 06 and 07 the cycles alternate arms. Keep the first-party front-left 45 degree camera. The lateral raise needs wider framing. Its review crop is 800 by 1000, centred horizontally, then fitted within the same portrait canvas.

This is an offline renderer input. It requires the original private V12 source GLB, Review 02 geometry and materials. No body or rendered assets belong in this repository. From engine/ this example streams frames 0 and 51 of the squat to a binary file.

```sh
python tools/sample_review_series.py /private/press/source.glb /private/hammer/layout.json /private/rev/01 01 0 51 > /private/poses.bin
```

Omit frame indices to stream all 180 frames. Consume sequential little-endian float32 positions then normals per mesh. Read counts and order from the supplied layout. Use the nine-mesh hammer layout for 01 to 08, including the original hidden weight buffers in bodyweight inputs. Only the first five meshes are emitted for 01 and 03. Use the chair layout with appended bench meshes for 09 to 12. Use the Raise Trial05 grip directory for 05, hammer cache for 07 and numbered Review 02 caches for the others.

The squats and hinge descend in 51 frames and rise in 39. The calf raise, lateral raise and curls use 36 frames out and 54 back. Both press variants use the original moving press geometry with shortened holds. Secondary motion is applied after interpolation. The torso follows the existing lower-body pose. Neither the source rig nor the app is edited.

Visual review remains open. Check the known press hand overlap, shoulder clearance, knees and clothing before promoting any demonstration. The knee and leg surface work is reserved for the separate model revision. This review does not include blinking, a full collision audit or a phone runtime test.
