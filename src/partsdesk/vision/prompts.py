"""What the part detector looks for. Changing a word means encoding and exporting the model again.

The model goes by looks, not by trade names. In our test photos it did not know "bushing", but it found the same
parts as rings and tubes, thin sleeves as cups, and angular parts only when asked for grey blocks. So the words were
chosen by what they find, and the inspector reads the plain name on the right. It is a hint, not an identification.
"""

PART_NAMES = {
    "metal ring": "ring", "steel ring": "ring", "metal disc": "disc", "round metal part": "round part",
    "metal tube": "tube", "tube": "tube", "metal cylinder": "cylinder", "3d model of a cylinder": "cylinder",
    "cup": "cup or sleeve", "gray block": "block", "metal object": "metal object", "wrapped object": "wrapped part",
}
PLATE_NAMES = ("metal plate with text", "riveted metal plate", "manufacturer plate")
