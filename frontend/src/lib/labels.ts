/** Plain words for the codes the backend uses. */
const LABELS: Record<string, string> = {
  CRITICAL: "Critical", WARN: "Warning", INFO: "Info",
  FIRE_SMOKE: "Fire or smoke", EXPLOSION: "Explosion", GAS_LEAK: "Gas leak", WEAPON_VISIBLE: "Weapon",
  PERIMETER_BREACH: "Break-in", PERSON_DOWN: "Person down", ZONE_LOITERING: "Loitering",
  NIGHT_PERIMETER_PERSON: "Person at night", REPEAT_VEHICLE_REENTRY: "Vehicle came back",
  LOW_BATTERY_RTH: "Low battery", ALTITUDE_ANOMALY: "Unsafe altitude",
  vlm: "Gemini", simulator: "Typed text", heuristic: "Typed text", cached: "Not analysed", unavailable: "Unavailable",
  static_continuation: "little change", clear_patrol: "nothing seen",
  HOVER_SIMULATED: "simulated hover", SIMULATOR: "simulated", SIMULATED_TELEMETRY: "simulated",
};

export const plain = (code: string) => LABELS[code] ?? code.toLowerCase().replaceAll("_", " ");
