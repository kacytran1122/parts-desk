"""What the part detector looks for. Changing a name means encoding and exporting the model again.

"Bushing" is missing on purpose: the model did not recognize that word in our test photos, but it
found the same parts as rings and tubes. A name is a hint for the inspector, not an identification.
"""

PART_NAMES = ("metal ring", "steel ring", "round metal part", "metal tube", "tube", "metal cylinder", "metal object")
PLATE_NAMES = ("metal plate with text", "riveted metal plate", "manufacturer plate")
