# Forge piece sizes

For placing pieces edge to edge. Measured from Forge World's own models on 2026-12-21, in world units (the `x`, `y` and `z` of `map_edit`), with
no rotation. How to measure others, and how to build with them: [ai-notes.md](ai-notes.md#big-builds).

Each range is where the piece ends, measured from its position. `-2 to 2` is centered; `0 to 2` starts at its position and goes one way.
Rocks, sandbags and a few others aren't here: the measuring command gives no size for them.
A size can include parts you don't walk on: `ramp_bridge_large` is 3.1 high, but the part you walk on only rises 2.5 over its length of 5.

## Blocks and floors

| Item | Size (x × y × z) | x | y | z |
|---|---|---|---|---|
| `block_1x1` | 1 × 1 × 1 | -0.5 to 0.5 | -0.5 to 0.5 | -0.5 to 0.5 |
| `block_1x1_flat` | 1 × 1 × 0.2 | -0.5 to 0.5 | -0.5 to 0.5 | -0.1 to 0.1 |
| `block_1x1_short` | 1 × 1 × 0.5 | -0.5 to 0.5 | -0.5 to 0.5 | 0 to 0.5 |
| `block_1x1_tall` | 1 × 1 × 2.5 | -0.5 to 0.5 | -0.5 to 0.5 | -1 to 1.5 |
| `block_1x1_tall_thin` | 1 × 0.5 × 3 | -0.5 to 0.5 | -0.3 to 0.2 | -1.5 to 1.5 |
| `block_1x2` | 2 × 1 × 1 | -1 to 1 | -0.5 to 0.5 | -0.5 to 0.5 |
| `block_1x4` | 4 × 1 × 1 | -2 to 2 | -0.5 to 0.5 | -0.5 to 0.5 |
| `block_2x1_flat` | 2 × 1 × 0.2 | -1 to 1 | -0.5 to 0.5 | -0.1 to 0.1 |
| `block_2x2` | 2 × 2 × 1 | -1 to 1 | -1 to 1 | -0.5 to 0.5 |
| `block_2x2_flat` | 2 × 2 × 0.2 | -1 to 1 | -1 to 1 | -0.1 to 0.1 |
| `block_2x2_short` | 2 × 2 × 0.5 | -1 to 1 | -1 to 1 | -0.2 to 0.3 |
| `block_2x2_tall` | 2 × 2 × 3 | -1 to 1 | -1 to 1 | -1.5 to 1.5 |
| `block_2x3` | 2 × 3 × 1 | -1 to 1 | -1.5 to 1.5 | -0.5 to 0.5 |
| `block_2x4` | 2 × 4 × 1 | -1 to 1 | -2 to 2 | -0.5 to 0.5 |
| `block_3x1_flat` | 3 × 1 × 0.2 | -1.5 to 1.5 | -0.5 to 0.5 | -0.1 to 0.1 |
| `block_3x3` | 3 × 3 × 1 | -1.5 to 1.5 | -1.5 to 1.5 | -0.5 to 0.5 |
| `block_3x3_flat` | 3 × 3 × 0.3 | -1.5 to 1.5 | -1.5 to 1.5 | -0.2 to 0.1 |
| `block_3x3_short` | 3 × 3 × 0.5 | -1.5 to 1.5 | -1.5 to 1.5 | -0.2 to 0.3 |
| `block_3x3_tall` | 3 × 3 × 3 | -1.5 to 1.5 | -1.5 to 1.5 | -1.5 to 1.5 |
| `block_3x4` | 4 × 3 × 1 | -2 to 2 | -1.5 to 1.5 | -0.5 to 0.5 |
| `block_4x4` | 4 × 4 × 1 | -2 to 2 | -2 to 2 | -0.5 to 0.5 |
| `block_4x4_flat` | 4 × 4 × 0.2 | -2 to 2 | -2 to 2 | -0.1 to 0.1 |
| `block_4x4_short` | 4 × 4 × 0.5 | -2 to 2 | -2 to 2 | -0.2 to 0.2 |
| `block_4x4_tall` | 4 × 4 × 3 | -2 to 2 | -2 to 2 | -1.5 to 1.5 |
| `block_5x1_flat` | 5 × 1 × 0.2 | -2.5 to 2.5 | -0.5 to 0.5 | -0.1 to 0.1 |
| `block_5x5_flat` | 5 × 5 × 0.2 | -2.5 to 2.5 | -2.5 to 2.5 | -0.1 to 0.1 |
| `dish` | 11.7 × 5.8 × 2 | -5.9 to 5.9 | -5.8 to 0 | -1.4 to 0.6 |
| `dish_door` | 11.7 × 5.8 × 2 | -5.9 to 5.9 | -5.8 to 0 | -1.4 to 0.6 |
| `corner_45` | 1.4 × 2 × 0.6 | -0.4 to 1 | -1 to 1 | 0 to 0.6 |
| `plat_2x2_corner` | 2 × 2 × 0.2 | -1 to 1 | -1 to 1 | 0 to 0.2 |
| `plat_4x4_corner` | 4 × 4 × 0.6 | -2 to 2 | -2 to 2 | -0.3 to 0.3 |
| `plat_landing_pad` | 4 × 6 × 1.3 | -2 to 2 | -4 to 2 | -0.3 to 1 |
| `plat_ramped` | 5 × 4.5 × 2.1 | -3 to 2 | -2.2 to 2.3 | -1 to 1.1 |
| `plat_4x4_tower` | 4 × 4 × 3 | -2 to 2 | -2 to 2 | -2 to 1 |
| `cylinder_small` | 3.6 × 3.6 × 4.3 | -1.8 to 1.8 | -1.8 to 1.8 | -3 to 1.3 |
| `cylinder_large` | 6.7 × 6.7 × 4.9 | -3.3 to 3.3 | -3.3 to 3.3 | -2 to 2.9 |
| `plat_y` | 3.5 × 3 × 0.2 | -1.5 to 2 | -1.5 to 1.5 | -0.1 to 0.1 |
| `plat_y_large` | 5 × 4 × 1.1 | -2.5 to 2.5 | -2 to 2 | -0.7 to 0.4 |

## Bridges, ramps and stairs

| Item | Size (x × y × z) | x | y | z |
|---|---|---|---|---|
| `bridge_2x1` | 1 × 2 × 0.6 | -0.5 to 0.5 | -1 to 1 | -0.2 to 0.4 |
| `bridge_2x2` | 2 × 2 × 0.6 | -1 to 1 | -1 to 1 | -0.2 to 0.4 |
| `bridge_2x3` | 3 × 2 × 0.6 | -1.5 to 1.5 | -1 to 1 | -0.2 to 0.4 |
| `bridge_2x5` | 5 × 2 × 0.6 | -2.5 to 2.5 | -1 to 1 | -0.2 to 0.4 |
| `bridge_diag` | 5 × 5 × 0.6 | -2.5 to 2.5 | -2.5 to 2.5 | -0.2 to 0.4 |
| `bridge_diag_short` | 4 × 4 × 0.6 | -2 to 2 | -2 to 2 | -0.2 to 0.4 |
| `stair_case` | 7 × 5 × 3.5 | -3 to 4 | -2 to 3 | -1.6 to 1.9 |
| `walkway` | 2 × 14 × 6.3 | -1 to 1 | -7 to 7 | 0 to 6.3 |
| `walkway_cover` | 2 × 12 × 2.7 | -1 to 1 | -6 to 6 | -1.7 to 1 |
| `bank_1x1` | 1 × 1 × 1 | -1 to 0 | 0 to 1 | -0.5 to 0.5 |
| `bank_1x2` | 1 × 2 × 1 | -1 to 0 | 0 to 2 | -0.5 to 0.5 |
| `bank_2x1` | 2 × 1 × 1 | -2 to 0 | 0 to 1 | -0.5 to 0.5 |
| `bank_2x2` | 2 × 2 × 1 | -2 to 0 | 0 to 2 | -0.5 to 0.5 |
| `ramp_1x2` | 2 × 1 × 1 | -1 to 1 | -0.5 to 0.5 | 0 to 1 |
| `ramp_1x2_shallow` | 2 × 1 × 0.5 | -1 to 1 | -0.5 to 0.5 | 0 to 0.5 |
| `ramp_2x2` | 2 × 2 × 1 | -1 to 1 | -1 to 1 | -0.5 to 0.5 |
| `ramp_2x2_steep` | 2 × 2 × 2 | -1 to 1 | -1 to 1 | 0 to 2 |
| `ramp_circular_small` | 2.3 × 4.6 × 2.2 | -2.3 to 0 | -2.3 to 2.3 | 0 to 2.2 |
| `ramp_circular_large` | 4 × 8 × 2.5 | 0 to 4 | -4 to 4 | 0 to 2.5 |
| `ramp_bridge_small` | 3 × 2 × 2.1 | -1.5 to 1.5 | -1 to 1 | 0 to 2.1 |
| `ramp_bridge_medium` | 4 × 2 × 2.6 | -2 to 2 | -1 to 1 | 0 to 2.6 |
| `ramp_bridge_large` | 5 × 2 × 3.1 | -2.5 to 2.5 | -1 to 1 | 0 to 3.1 |
| `ramp_4x2` | 4 × 2.4 × 3.2 | -2 to 2 | -1.2 to 1.2 | 0 to 3.2 |
| `ramp_stunt` | 4 × 2.4 × 1.5 | -2 to 2 | -1.2 to 1.2 | 0 to 1.5 |
| `dlc_bridge_down` | 11.7 × 5.4 × 2 | -5.1 to 6.7 | -2.7 to 2.7 | 0.2 to 2.2 |
| `ff_cex_catwalk_straight` | 4.5 × 1.2 × 0.3 | -2.2 to 2.2 | -0.6 to 0.6 | -0.3 to 0.1 |
| `ff_cex_catwalk_short` | 2.4 × 1.8 × 0.4 | -1.2 to 1.2 | -0.9 to 0.9 | -0.3 to 0.1 |
| `ff_cex_catwalk_bend_left` | 4.6 × 2.8 × 0.3 | -2.3 to 2.3 | -1.4 to 1.4 | -0.3 to 0.1 |
| `ff_cex_catwalk_bend_right` | 4.6 × 2.8 × 0.3 | -2.2 to 2.4 | -1.7 to 1.1 | -0.3 to 0 |
| `ff_cex_catwalk_angled` | 1.1 × 3 × 0.8 | -0.5 to 0.5 | -1.5 to 1.5 | -0.4 to 0.4 |
| `ff_cex_catwalk_lg` | 7 × 1.1 × 0.2 | -3.5 to 3.5 | -0.5 to 0.5 | -0.1 to 0 |

## Walls, doors and rails

| Item | Size (x × y × z) | x | y | z |
|---|---|---|---|---|
| `crenelation` | 2 × 0.3 × 1.3 | -1 to 1 | -0.2 to 0.1 | -0.8 to 0.5 |
| `crenelation_notched` | 0.2 × 2.5 × 1 | -0.1 to 0.1 | -1.2 to 1.2 | -0.5 to 0.5 |
| `cover_glass` | 2.5 × 4 × 2.1 | -1.1 to 1.4 | -2 to 2 | -1.2 to 0.9 |
| `railing_short` | 0.2 × 1 × 0.4 | -0.1 to 0.1 | -0.5 to 0.5 | 0 to 0.4 |
| `railing_medium` | 0.2 × 2 × 0.4 | -0.1 to 0.1 | -1 to 1 | 0 to 0.4 |
| `railing_long` | 0.2 × 3 × 0.4 | -0.1 to 0.1 | -1.5 to 1.5 | 0 to 0.4 |
| `door` | 2 × 0.4 × 2 | -1 to 1 | -0.2 to 0.2 | -1 to 1 |
| `door_double` | 2 × 0.2 × 1 | -1 to 1 | -0.1 to 0.1 | 0 to 1 |
| `window` | 2 × 0.2 × 1 | -1 to 1 | -0.1 to 0.1 | -0.5 to 0.5 |
| `window_double` | 2 × 0.2 × 2 | -1 to 1 | -0.1 to 0.1 | -1 to 1 |
| `wall` | 2 × 0.2 × 2 | -1 to 1 | -0.1 to 0.1 | -1 to 1 |
| `wall_double` | 4 × 0.2 × 2 | -2 to 2 | -0.1 to 0.1 | -1 to 1 |
| `wall_corner` | 2 × 2 × 1 | -0.6 to 1.4 | -0.7 to 1.3 | -0.5 to 0.5 |
| `wall_curved` | 0.4 × 2.2 × 2 | -0.1 to 0.2 | -1.1 to 1.1 | -1 to 1 |
| `wall_coliseum` | 10 × 0.5 × 12 | -5 to 5 | -0.2 to 0.2 | -6 to 6 |
| `window_coliseum` | 18.6 × 1 × 6 | -9.6 to 9 | -0.5 to 0.5 | -3 to 3 |
| `tunnel_short` | 2 × 1 × 2 | -1 to 1 | -0.5 to 0.5 | 0 to 2 |
| `tunnel_long` | 3 × 3 × 2 | -1.5 to 1.5 | -1.5 to 1.5 | 0 to 2 |
| `ff_cex_cover_sm` | 0.7 × 0.2 × 0.8 | -0.3 to 0.3 | -0.1 to 0.1 | 0 to 0.8 |
| `ff_cex_hallway_blocker` | 1 × 4.2 × 1.6 | -0.5 to 0.5 | -2 to 2.3 | 0 to 1.6 |
| `ff_cex_cover_lg` | 0.1 × 1.4 × 2.1 | -0.1 to 0.1 | -0.7 to 0.7 | 0 to 2.1 |
| `ff_cex_wall_sm_forerunner` | 0.1 × 1.4 × 1.8 | -0.1 to 0.1 | -0.7 to 0.7 | -0.1 to 1.7 |
| `ff_cex_wall_lg_forerunner` | 1.2 × 0.1 × 2.1 | -0.6 to 0.6 | -0.1 to 0.1 | -1.1 to 1 |

## Buildings and braces

| Item | Size (x × y × z) | x | y | z |
|---|---|---|---|---|
| `sniper_nest` | 4.8 × 2 × 3.7 | -2.4 to 2.4 | -1 to 1 | 0 to 3.7 |
| `bunker_low` | 3.1 × 2.5 × 1.8 | -1.6 to 1.6 | -1.2 to 1.2 | -0.9 to 1 |
| `bunker_covered` | 3.1 × 2.5 × 2 | -1.6 to 1.6 | -1.2 to 1.2 | -1 to 1 |
| `bunker_full` | 4 × 4 × 2 | -1.5 to 2.5 | -1.5 to 2.5 | -0.9 to 1.1 |
| `bunker_gulch` | 11 × 5.5 × 2.7 | -5.5 to 5.5 | -5.5 to 0 | -1 to 1.7 |
| `bunker_stairs` | 4.7 × 5.1 × 3.3 | -2.9 to 1.8 | -2.4 to 2.7 | -1 to 2.3 |
| `pyramid` | 15 × 7.5 × 3.5 | -7.5 to 7.5 | -4.5 to 3 | -2 to 1.5 |
| `tower` | 4.8 × 4.8 × 4.7 | -2.4 to 2.4 | -2.4 to 2.4 | 0 to 4.7 |
| `tower_3_story` | 6.7 × 5 × 6.2 | -3.4 to 3.4 | -2.5 to 2.5 | -1.4 to 4.8 |
| `tower_tall` | 4 × 5.5 × 6.3 | -2 to 2 | -2.7 to 2.8 | 0 to 6.3 |
| `room_double` | 5.5 × 3.9 × 2.6 | -2.8 to 2.7 | -1.9 to 2 | 0 to 2.6 |
| `room_triple` | 12.2 × 5.9 × 3.7 | -6.1 to 6.1 | -3 to 3 | -1.5 to 2.2 |
| `antenna` | 1.2 × 0.9 × 3.5 | -0.7 to 0.5 | -0.5 to 0.5 | 0 to 3.5 |
| `antenna_dish` | 7.4 × 8.6 × 5 | -2.6 to 4.8 | -4.3 to 4.3 | -0.7 to 4.3 |
| `brace` | 0.5 × 3.1 × 3 | -0.3 to 0.3 | -1.5 to 1.5 | -1.5 to 1.5 |
| `brace_large` | 2 × 10.5 × 4.5 | -2 to 0 | -9 to 1.5 | -2 to 2.5 |
| `brace_tunnel` | 5 × 2.4 × 5.9 | -1.9 to 3.1 | -1.2 to 1.2 | -1 to 4.9 |
| `ff_column` | 0.3 × 0.3 × 1 | -0.1 to 0.1 | -0.1 to 0.1 | 0 to 1 |
| `teleporter_frame` | 1.4 × 1.4 × 1.3 | -0.7 to 0.7 | -0.7 to 0.7 | -0.1 to 1.2 |
| `ff_strut` | 1 × 1.6 × 4.2 | -0.5 to 0.5 | -0.8 to 0.8 | -2 to 2.2 |
| `ff_cex_bunker` | 6.4 × 3.2 × 4.1 | -3.1 to 3.3 | -1.6 to 1.6 | -1.3 to 2.8 |
| `ff_cex_gunner_nest` | 2 × 5.7 × 2.4 | -1 to 1 | -2.9 to 2.9 | -0.5 to 1.9 |

## Large scenery

| Item | Size (x × y × z) | x | y | z |
|---|---|---|---|---|
| `ff_thorage_falcon_default` | 3.8 × 3.3 × 1.4 | -2.1 to 1.6 | -1.6 to 1.6 | 0 to 1.4 |
| `ff_thorage_phantom` | 11 × 6.7 × 4.6 | -6.1 to 4.9 | -3.3 to 3.3 | -0.7 to 3.9 |
| `ff_thorage_spirit` | 11.2 × 5.9 × 2.6 | -6.4 to 4.8 | -3 to 3 | 0.9 to 3.5 |
| `ff_thorage_pelican` | 10.2 × 8.4 × 3.5 | -5 to 5.2 | -4.2 to 4.2 | 0.1 to 3.6 |
| `ff_thorage_anti_air_cannon` | 2.8 × 1.3 × 1.5 | -1.1 to 1.7 | -0.6 to 0.6 | 0 to 1.5 |
| `ff_cex_tree_life` | 8 × 7.7 × 16.3 | -3 to 5 | -4.4 to 3.3 | -0.4 to 15.9 |
