# Map boundaries

Where each multiplayer map's soft ceiling is, and how far out objects can go. Use it to keep a build inside the playable space, or to build above
it on purpose. World units, the same `x`, `y` and `z` as `map_edit`. The script function `get_distance_to` and the coordinate snippets count in
tenths, so multiply by 10 there. Firefight and campaign maps aren't here. Measured 2026-12-23.

| Map | Barrier x / y / z | Object space x / y / z | Room above | Items |
|---|---|---|---|---|
| Anchor 9 | -21.5 to 19.2 / -13.1 to 24.3 / -6.6 to 5.4 | -33.9 to 26.1 / -40 to 70 / -27.8 to 30 | 24.6 | 102 |
| Battle Canyon | -24 to 26.4 / -12 to 11.9 / -2 to 9.6 | -4413.8 to 2271.3 / -2261.9 to 3172.2 / -35.9 to 279.9 | 270.3 | 161 |
| Boardwalk | 185.3 to 255.3 / -48.5 to 8.6 / -30 to 4 | 180.3 to 262.7 / -47.5 to 2.6 / -12.8 to 6.5 | 2.5 | 121 |
| Boneyard | 168.2 to 322.9 / 39 to 146.5 / -41 to 3.4 | 171.7 to 370 / -67.7 to 223.2 / -90 to 120 | 116.6 | 96 |
| Breakneck | -31.3 to 32.7 / -44.7 to 30.8 / -12.1 to 22.8 | -1999.4 to 600.2 / -2652.2 to 741.5 / -16.5 to 2038 | 2015.2 | 218 |
| Breakpoint | -66.1 to 45.6 / -57.1 to 47.9 / -50.4 to 16.4 | -419.3 to 306.6 / -152.1 to 263.8 / -208.2 to 206.4 | 190.0 | 119 |
| Condemned | -27 to 34 / -26 to 31 / -39 to 11 | -484.4 to 491.1 / -266.3 to 672.3 / -338 to 433 | 422.0 | 125 |
| Countdown | -174.2 to -135.6 / -20.5 to 17.6 / -2.6 to 10.9 | -387.4 to -131.6 / -59.7 to 61.1 / -4.4 to 24.5 | 13.6 | 121 |
| Forge World | -130.4 to 184.8 / -266.3 to 278.3 / -147.4 to 75.2 | -203.6 to 277.7 / -360.8 to 324.9 / -25 to 117.8 | 42.6 | 348 |
| High Noon | 2.2 to 41.2 / -28.7 to 19.8 / -11.1 to 3.6 | -2749.8 to 108.5 / -1471.5 to 1498.8 / -728.4 to 226.4 | 222.8 | 209 |
| Highlands | -59.3 to 65.8 / -42.4 to 42.9 / -39.3 to 14.2 | -465.5 to 592.1 / -636 to 195.4 / -81.9 to 260.7 | 246.5 | 116 |
| Penance | -18.8 to 15.3 / -20.8 to 17.3 / -27.8 to 12.9 | -92.9 to 79.5 / -92.4 to 71.7 / -65.1 to 98.6 | 85.7 | 112 |
| Powerhouse | 101.1 to 165.6 / 214.4 to 268.1 / 24.6 to 49.2 | -19.2 to 206.4 / 2.8 to 310.8 / -0.7 to 83.3 | 34.1 | 123 |
| Reflection | none | -43.8 to -11 / -194.9 to -157.2 / 198.7 to 260.3 | | 117 |
| Ridgeline | -43.8 to 38.5 / -51.7 to 53.1 / -83.2 to -4.1 | -1380.7 to 1123.1 / -1176.5 to 322.2 / -306.8 to 515.8 | 519.9 | 232 |
| Solitary | -23.4 to 14.1 / -20.3 to 17.1 / -7.1 to 7.8 | -2741.6 to 2694.8 / -2810.2 to 2672.1 / -402 to 59.2 | 51.4 | 197 |
| Spire | -220 to -27.2 / -475.7 to -252.7 / -139.8 to -9.7 | -807.5 to 19.2 / -846.4 to -239.3 / -175.4 to 21.7 | 31.4 | 100 |
| Sword Base | -142.2 to -110.1 / 25.1 to 64.9 / 21.4 to 35.1 | -142 to -106.4 / 25.5 to 59.8 / 21.4 to 38 | 2.9 | 116 |
| Tempest | -46.6 to 48.3 / -73.6 to 52.4 / -5.2 to 24.2 | -106.1 to 167.5 / -184.4 to 113.5 / -23.7 to 54.4 | 30.2 | 347 |
| Zealot | -15.8 to 18.2 / -22.6 to 25.4 / -5.9 to 13.3 | -26.8 to 26.8 / -21.2 to 18 / -7.7 to 14.3 | 1.0 | 109 |

- **Barrier:** the outer limits of the invisible wall and ceiling around the map, from its own mesh. The real shape is irregular and lies inside
  these limits, so a point inside them can still be outside the barrier. `map_check` tests spawn points and labeled objects against the real shape.
  Checked against 335 maps: on 301 of them every spawn point is inside
  these limits. The rest have some or all of them outside, such as the four maps below.
- **Kill volumes and safe zone** (not in the table): each map also has places that kill players, such as all the water on Forge World, up to `z` 1.7
  to 1.9, and a safe zone that kills players who leave it. Neither kills [invincible players](#building-above-the-barrier). `map_check` lists the
  spawn points in the first, and what's outside the second.
- **Object space:** where a map file can store an object. It's also `bounds` in `map_info`. Some files say -20000 to 20000 there, which only means
  that no real limits were saved with them: use this table instead.
- **Room above:** object space left over the top of the barrier.
- **Items:** how many different things can be placed on the map (`map_items` lists them). Only Forge World and Tempest have the full set of building
  pieces. `wall_coliseum` is on those two and Condemned; `block_5x5_flat` is on all of them.

## Building above the barrier

From above, the barrier only works one way. Players who start up there aren't held back by it and can fall through it into the map, but they can't
get back up. That makes room for sky maps, very long courses, and drops into the map from high up. Off to the side, nothing brings a player back in.
Maps are already played there: Ellul, Prolonged, Think Twice and Unconquered come with MCC, and all their spawn points are above Forge
World's barrier, at `z` 80 to 93. Look at one with `map_info` before you build your own (`forgeworld_ellul_031.mvar`, `forgeworld_prolonged_031.mvar`,
and so on, in MCC's `hopper_map_variants` folder).

- **Forge World:** everything above `z` 75.3 is over the barrier, with 42 units of room.
- **Breakneck** has the most room: 2015 units. It has fewer pieces, but `block_5x5_flat` and nine ramps are there. Players have to be invincible: its
  safe zone ends at `z` 24.9, and it kills at once.
- **Do players die up there?** Only outside the safe zone, or in one of the map's kill volumes (some of Forge World's reach over the barrier).
  Forge World's safe zone goes up to `z` 96.7, so those four maps are inside it. Higher than that, players have about ten seconds, as in a soft kill
  boundary. That's plenty to fall back in: 10 units take about 2 seconds, and 100 take 7. It goes wrong when a floor holds them up there.
  `map_check` says how far the fall is.
- **Other maps' safe zones**, going by their files (not tried in the game): Boardwalk, Boneyard, Breakpoint, Countdown, Highlands, Powerhouse, Spire
  and Tempest give a countdown too (Breakpoint kills at once further out). Anchor 9, Battle Canyon, Breakneck, Condemned, High Noon, Penance,
  Reflection, Ridgeline, Solitary, Sword Base and Zealot kill at once.
- **Invincible players:** with `current_player.biped.set_invincibility(1)` every tick, nothing here kills them: no safe zone, kill volume or Forge
  boundary. The "Invulnerable" damage resistance trait doesn't do that. They can also go under Forge World's water. That's fine for some modes and a
  problem for others, because then only the script can bring back someone who fell in.
- **Falling:** don't count on anything to stop players who fall. Put a kill boundary (`spawning_kill`) under the build, or a safe boundary (`spawning_safe`) around it,
  as Prolonged and Think Twice do. Those don't kill invincible players, so for them the script has to bring back anyone who falls.
- **Spawn points** have to be up there too. A gametype that places players itself may put them back under the barrier.
