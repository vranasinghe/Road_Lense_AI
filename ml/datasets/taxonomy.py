"""The seven vehicle classes, and how each dataset's own names map to them.

The rules for people drawing boxes are in docs/ANNOTATION.md. A name missing here stops the
preparation, so a new or renamed source class can never be dropped in silence.
"""

CLASSES = ("car", "motorcycle", "three_wheeler", "bus", "truck", "van", "bicycle")
# The classes that the pretrained COCO model also has.
SHARED = ("car", "motorcycle", "bus", "truck", "bicycle")

# A vehicle, but none of the seven, or of unknown type. It is not trained as a class, and in an
# evaluation a detection on it is neither right nor wrong.
IGNORE = "ignore"

UVH_26 = {
    "Hatchback": "car",
    "Sedan": "car",
    "SUV": "car",
    "MUV": "car",  # three rows of seats, but built and driven as a car
    "Bus": "bus",
    "Mini-bus": "bus",
    "Truck": "truck",
    "LCV": "truck",  # light goods vehicles: small lorries and pickups
    "Three-wheeler": "three_wheeler",
    "Two-wheeler": "motorcycle",  # motorbikes and scooters, with the rider
    "Tempo-traveller": "van",  # passenger van with a tall roof
    "Van": "van",
    "Bicycle": "bicycle",
    "Others": IGNORE,  # tractors and special vehicles
}


def mapping(names: set[str], table: dict[str, str]) -> dict[str, str]:
    if unknown := sorted(names - set(table)):
        raise ValueError(f"No rule for the source classes {', '.join(unknown)}")
    return {name: table[name] for name in names}
