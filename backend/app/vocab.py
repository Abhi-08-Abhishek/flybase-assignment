"""Object words shared by the text parser, the tracker and search."""
from __future__ import annotations

import re

from .schemas import DetectedObject

VEHICLE_WORDS: dict[str, str] = {
    "truck": "truck", "pickup": "truck", "f150": "truck", "lorry": "truck",
    "car": "car", "sedan": "car", "hatchback": "car", "coupe": "car", "taxi": "car",
    "van": "van", "minivan": "van",
    "suv": "suv", "jeep": "suv",
    "bus": "bus", "minibus": "bus",
    "motorcycle": "motorcycle", "motorbike": "motorcycle", "scooter": "motorcycle",
    "bicycle": "bicycle", "bike": "bicycle",
}
PERSON_WORDS = {
    "person", "man", "woman", "intruder", "trespasser", "robber", "thief", "burglar", "pedestrian", "guard", "individual", "someone", "anyone", "somebody", "who",
}
COLORS = {
    "blue", "white", "black", "red", "silver", "gray", "green", "yellow", "orange", "brown", "purple", "beige", "gold",
}
_IRREGULAR = {"people": "person", "men": "man", "women": "woman", "thieves": "thief", "grey": "gray", "buses": "bus", "bus": "bus", "minibuses": "minibus", "gas": "gas"}
_FILLER = set(
    "a an the this that these those i me my you it its he she they and or of in on at to for from by with near "
    "is are was were be been do does did has have had can could should would will not no "
    "show list find give tell display search see seen look get what when where which how why many much times time twice once "
    "all any some every each there here event video frame clip footage scene object thing happen happened happening "
    "spot spotted visible detected today mission patrol during between please".split()
)


def words(text: str) -> list[str]:
    """Lowercase singular words; 'F-150' and 'F 150' become 'f150'."""
    cleaned = re.sub(r"\bf[\s-]?150s?\b", "f150", text.lower())
    result = []
    for word in re.findall(r"[a-z0-9]+", cleaned):
        if word in _IRREGULAR:
            word = _IRREGULAR[word]
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        result.append(word)
    return result


def vehicle_type(label: str) -> str | None:
    # The last vehicle word is the head noun: "pickup truck", "car transporter van".
    return next((VEHICLE_WORDS[w] for w in reversed(words(label)) if w in VEHICLE_WORDS), None)


def index_terms(obj: DetectedObject) -> str:
    """Words stored for search, so 'Blue Ford F150' is also found as a truck and a vehicle."""
    terms = [obj.category, *words(obj.color or ""), *words(obj.label)]
    if obj.category == "vehicle" and (kind := vehicle_type(obj.label)):
        terms.append(kind)
    return " ".join(dict.fromkeys(terms))


def content_terms(query: str) -> list[str]:
    """Query words that carry meaning, in order, without filler. A car park is a place, not a car."""
    query = re.sub(r"\bcar[\s_-]parks?\b", "park", query.lower())
    return list(dict.fromkeys(w for w in words(query) if w not in _FILLER))


def required_groups(terms: list[str]) -> list[list[str]]:
    """Object names and colours in a query. A match needs one of each; other words only influence ranking."""
    objects = [("person" if t in PERSON_WORDS else t) for t in terms if t in VEHICLE_WORDS or t in PERSON_WORDS or t in OBJECT_WORDS]
    colors = [t for t in terms if t in COLORS]
    return [group for group in (objects, colors) if group]


OBJECT_WORDS = {"vehicle", "animal", "deer", "dog", "cat", "package", "parcel"}

_MAKES = {"ford", "f150", "toyota", "honda", "tesla", "bmw", "audi", "mercedes", "nissan", "hyundai", "kia", "chevrolet", "dodge", "volkswagen", "tata", "mahindra", "jeep"}
_STATE_WORDS = {"parked", "parking", "moving", "stationary", "stopped", "waiting", "driving", "light", "dark", "bright", "pale"}


def canonical_identity(obj: DetectedObject) -> tuple[str, str]:
    """(tracking key, display label). Wording such as 'parked' or 'light' is not a different object."""
    if obj.category == "person":
        return "person:unidentified", "Person"
    kept = [w for w in obj.label.split() if w.lower().strip(".,") not in _STATE_WORDS]
    label = " ".join(w[:1].upper() + w[1:] for w in kept) or obj.label.strip()
    tokens = words(label)
    if obj.category == "vehicle" and (kind := vehicle_type(label)):
        color = next((w for w in [*words(obj.color or ""), *tokens] if w in COLORS), "")
        makes = sorted({w for w in tokens if w in _MAKES} | ({"ford"} if "f150" in tokens else set()))
        return "vehicle:" + "_".join(filter(None, [color, *makes, kind])), label
    return f"{obj.category}:{'_'.join(tokens)}", label


# Light and shadow make these look alike on camera; any other colour difference means another vehicle.
_SIMILAR_COLORS = [{"white", "silver", "gray", "beige", "gold"}, {"black", "gray", "brown"}]


def colors_clash(a: str, b: str) -> bool:
    first = {w for w in words(a) if w in COLORS}
    second = {w for w in words(b) if w in COLORS}
    if not first or not second or first & second:
        return False
    return not any(first & group and second & group for group in _SIMILAR_COLORS)


_NOT_A_FIRE = r"(?!\s*(?:truck|engine|hydrant|extinguisher|station|exit|alarm|fighter|escape|department|lane|detector))"
_HAZARD_PATTERNS = {
    "fire": rf"\b(?:fire|flames?|blaze|burning){_NOT_A_FIRE}\b",
    "smoke": rf"\bsmoke{_NOT_A_FIRE}\b",
    "weapon": r"\b(?:guns?|rifles?|pistols?|kni(?:fe|ves)|machetes?|weapons?|firearms?|armed)\b",
    "explosion": r"\b(?:explosions?|explod\w+|blast)\b",
    "gas_leak": r"\b(?:gas (?:leak\w*|smell)|leaking gas|smell of gas|(?:gas|chemical) spill|chemical leak\w*)\b",
    "intrusion": r"\b(?:intruders?|robber\w*|thie(?:f|ves)|burglar\w*|trespass\w*|climb\w*|break(?:s|ing)? in(?:to)?|broke in(?:to)?|cut(?:s|ting)? (?:through )?(?:the )?(?:fence|lock)|jump\w* (?:over )?(?:the )?(?:fence|wall|gate)|forc\w+ (?:open )?(?:the )?(?:gate|door))\b",
    "person_down": r"\b(?:lying|collaps\w*|unconscious|motionless|injured|fallen)\b",
}


def find_hazards(text: str, has_person: bool) -> list[str]:
    """Hazard words in positive text. Break-ins and injuries need a person in the scene."""
    return [
        name for name, pattern in _HAZARD_PATTERNS.items()
        if re.search(pattern, text.lower()) and (has_person or name not in ("intrusion", "person_down"))
    ]
