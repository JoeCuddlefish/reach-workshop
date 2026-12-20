// Names for settings RVT stores as numbers, so the settings form can show "Slayer" rather than 1.
// Taken from ReachVariantTool's own editor (David J. Cobb, GPL-3.0): the gametype category and icon lists, the
// map list (map permissions), the loadout name list, the HUD widget positions and the Option Visibility tree.
"use strict";

const CATEGORIES = [
  [-1, "Forge / None"], [0, "Capture the Flag"], [1, "Slayer"], [2, "Oddball"], [3, "King of the Hill"], [4, "Juggernaut"],
  [5, "Territories"], [6, "Assault"], [7, "Infection"], [8, "Unknown/Blank (VIP?)"], [9, "Invasion"], [10, "Stockpile"],
  [12, "Race"], [13, "Headhunter"], [16, "Action Sack"],
];

const ICONS = [[-1, "None"], ...["Capture the Flag", "Slayer", "Oddball", "King of the Hill", "Juggernaut", "Territories", "Assault", "Infection", "VIP", "Invasion", "Invasion Slayer", "Stockpile", "Action Sack", "Race and Rally", "Rocket Race", "Grifball", "Soccer", "Headhunter", "Crosshair", "Wheel", "Insane", "Bunker", "Health", "Defend Castle", "Arrow In Box", "Infinity", "Forerunner Terminal", "8-Ball", "Noble Team Insignia", "Covenant Insignia", "Capture Waypoint"].map((n, i) => [i, n])];

const MAPS = [[1000, "Sword Base"], [1001, "Unused (DLC Sword Base)"], [1020, "Countdown"], [1035, "Boardwalk"], [1040, "Zealot"], [1055, "Powerhouse"], [1056, "Unused (DLC Powerhouse)"], [1080, "Boneyard"], [1150, "Reflection"], [1200, "Spire"], [1500, "Condemned"], [1510, "Highlands"], [2001, "Anchor 9"], [2002, "Breakpoint"], [2004, "Tempest"], [3006, "Forge World"], [10010, "Penance"], [10020, "Battle Canyon"], [10030, "Ridgeline"], [10050, "Breakneck"], [10060, "High Noon"], [10070, "Solitary"]];

// Index 0 is "[No Name]", which RVT saves as "default"; the rest are built-in loadout name 0, 1, …
const LOADOUT_NAMES = [["default", "(No name)"], ...["Noble 1", "Noble 2", "Noble 3", "Noble 4", "Noble 5", "Noble 6", "Carter", "Kat", "Jorge", "Emile", "Jun", "Thom", "Rosenda", "Danny", "John", "Kelly", "Linda", "Sam", "Kurt", "Jerry", "Jimmy", "Bobby", "Marlo", "Omar", "Juggernaut", "Berserker", "Maverick", "Zombie", "Demon", "Angel", "Redshirt", "Ling Ling", "Pookie", "FNG", "Noob", "Camper", "Specter", "Bunker", "Claymore", "Firebase", "Intel", "Ninja", "Power", "Cobra", "Eagle", "Hog", "Bear", "Warrior", "Deceiver", "Ranger", "Zealot", "Royal Zealot", "Assassin", "Dark Assassin", "Champion", "Gladiator", "Sentry", "Warden", "Saboteur", "Spec Ops", "Scout", "Guard", "Air Assault", "Marksman", "Recon", "Sharpshooter", "Operator", "Grenadier", "Medic", "Corpsman", "Stalker", "Demolitions", "Infiltrator", "Security", "Sprint", "Evade", "Armor Lock", "Active Camo", "Hologram", "Drop Shield", "Jet Pack"].map((n, i) => [i, n])];

const WIDGET_POSITIONS = ["Top Left", "Top Center", "Top Right", "Upper Left", "Upper Center", "Upper Right", "Lower Left", "Lower Center", "Lower Right", "Bottom Left", "Bottom Center", "Bottom Right (Meter Only)"].map((n, i) => [i, n]);

/** MCC's built-in lobby options, by their Option Visibility index: [{group, name, index}]. */
function engineOptions() {
  const out = [];
  const add = (group, index, name) => out.push({ group, index, name });
  const traits = (group, base, skipWeapons) => {
    const g = (sub, list) => list.forEach(([i, n]) => add(`${group} › ${sub}`, base + i, n));
    g("Defense", [[0, "Damage Resistance"], [1, "Health Multiplier"], [2, "Health Recharge Rate"], [3, "Shield Multiplier"], [4, "Shield Recharge Rate"], [5, "Overshield Recharge Rate"], [6, "Headshot Immunity"], [7, "Assassination Immunity"], [8, "Cannot Die from Damage"], [9, "Shield Vampirism"]]);
    g("Offense", [[10, "Damage Multiplier"], [11, "Melee Multiplier"], ...(skipWeapons ? [] : [[12, "Primary Weapon"], [13, "Secondary Weapon"]]), [14, "Armor Ability"], [15, "Grenade Count"], [16, "Grenade Regeneration"], [19, "Weapon Pickup"], [17, "Infinite Ammo"], [20, "Ability Usage"], [18, "Infinite Abilities"], [21, "Drop Armor Ability on Death"]]);
    g("Movement", [[22, "Movement Speed"], [23, "Player Gravity"], [24, "Vehicle Use"], [25, "Jump Height"], [26, "Double Jump"]]);
    g("Appearance", [[31, "Active Camo"], [30, "Visible Waypoint"], [34, "Visible Name"], [33, "Forced Color"], [32, "Aura"]]);
    g("Sensors", [[27, "Motion Tracker Mode"], [28, "Motion Tracker Range"], [29, "Directional Damage Indicator"]]);
  };
  ["Score to Win", "Teams Enabled", "Reset Map on New Round", "Round Time Limit", "Sudden Death Time", "Perfection Enabled", "Number of Rounds", "Rounds to Win"].forEach((n, i) => add("General Settings", i, n));
  ["Synchronize with Team", "Respawn with Teammate", "Respawn at Location", "Respawn on Kills", "Lives per Round", "Team Lives per Round", "Respawn Time", "Suicide Penalty", "Betrayal Penalty", "Respawn Time Growth", "Loadout Camera Time", "Respawn Traits Duration"].forEach((n, i) => add("Respawn Settings", 8 + i, n));
  ["Observers", "Team Changing", "Friendly Fire", "Betrayal Booting", "Proximity Voice", "Don't Team-Restrict Voice Chat", "Allow Dead Players to Talk"].forEach((n, i) => add("Social Settings", 55 + i, n));
  [[62, "Grenades on Map"], [63, "Abilities on Map"], [64, "Turrets on Map"], [65, "Shortcuts on Map"], [66, "Powerups on Map"], [67, "Indestructible Vehicles"], [80, "Primary Weapon"], [81, "Secondary Weapon"], [103, "Weapon Set"], [104, "Vehicle Set"], [210, "Red Powerup Duration"], [211, "Blue Powerup Duration"], [212, "Custom Powerup Duration"]].forEach(([i, n]) => add("Map and Game Settings", i, n));
  add("Loadouts", 1091, "Spartan Loadouts Enabled");
  add("Loadouts", 1182, "Elite Loadouts Enabled");
  for (const [species, base] of [["Spartan", 1092], ["Elite", 1183]]) {
    for (let tier = 0; tier < 3; tier++) {
      for (let l = 0; l < 5; l++) {
        const oi = base + l * 6 + tier * 30;
        const group = `Loadouts › ${species} Tier ${tier + 1} › Loadout ${l + 1}`;
        [[1, "Name"], [2, "Primary Weapon"], [3, "Secondary Weapon"], [4, "Armor Ability"], [5, "Grenade Count"], [0, "Hide Loadout"]].forEach(([i, n]) => add(group, oi + i, n));
      }
    }
  }
  traits("All Player Traits", 391);
  [[213, "Enable Open-Channel Voice"], [214, "Edit Mode Access"], [215, "Edit Mode Respawn Time"]].forEach(([i, n]) => add("Forge", i, n));
  traits("Forge › Editor Traits", 216);
  // RVT lists these as unused or non-functional in MCC.
  traits("Unused › Base Player Traits", 68, true); // its weapons are under Map and Game
  traits("Unused › Respawn Traits", 20);
  traits("Unused › Red Powerup Traits", 105);
  traits("Unused › Blue Powerup Traits", 140);
  traits("Unused › Custom Powerup Traits", 175);
  for (let i = 0; i < 4; i++) traits(`Unused › Scripted Traits ${i}`, 251 + 35 * i);
  return out;
}

/** Value names for a setting, by its path with list positions as "*": [[value, name], …]. */
const VALUES = {
  "metadata/engine_category": CATEGORIES,
  "metadata/engine_icon": ICONS,
  "loadouts/palettes/*/*/name": LOADOUT_NAMES,
  "script/widgets/*/position": WIDGET_POSITIONS,
};

/** What these settings do, in place of RVT's "index" wording now that they show names. */
const HINTS = {
  "metadata/engine_category": "Which category MCC lists the gametype under. Forge gametypes use Forge / None.",
  "metadata/engine_icon": "The icon MCC shows next to the gametype.",
  "loadouts/palettes/*/*/name": "The loadout's name in the loadout menu.",
  "script/widgets/*/position": "Where the widget sits on screen. Only meters can go Bottom Right.",
};

module.exports = { VALUES, HINTS, MAPS, engineOptions };
