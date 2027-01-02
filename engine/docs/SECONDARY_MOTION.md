# Upper-body motion trial

Offline experiment for V12 Review 02. The three-second timing trial stays unchanged. The layer acts on private evaluated mesh buffers before drawing from the fixed 45 degree camera. No app assets were replaced.

For each of the two body primitives, resolve JOINTS_0 through the skin joint table and pass node indices and WEIGHTS_0 to secondary_motion.influence. Only use this V12 joint order. At 30 fps, sample two cycles of review_tempo with the 09 curve for both curls and the 11 curve for the press. Freeze the resting arm and weight on 06 as in Review 01. Use fresh writable position and normal arrays in the original primitive order. Call secondary_motion.frame(number, index, data, masks) with indices 0 through 179. The motion repeats at 180. Do not accumulate offsets between frames.

The test adds a small chest expansion, shoulder movement, head compensation and a modest turn towards each side in the standing alternating curl. The seated press already includes substantial shoulder travel, so its additions are smaller. The legs, shorts, shoes and bench retain the source motion. This is an artistic trial of secondary movement. It has no breathing sensor data, independent biomechanics validation, facial animation or new knee work. The original press grip contacts remain open. Review the result before extending it to other movements.

## Second trial

Pass emphasis=1.35 to frame for a modest increase in ribcage expansion and shoulder travel. The default 1.0 retains the first trial. The additional displacement fades towards the neck and the supported part of the back. The angle of the spine, head compensation, rep timing and camera stay the same. The parameter is a preview control. A value of 1.35 does not imply a 35 percent change in every landmark. Compare the two versions at normal speed and check clearance before using the trial on any other model.
