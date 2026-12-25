// What the camera looks for in each step: our words, the training photos, and the shape of the paper.
import type { Kind } from "../backends/types";

export const TRAINING_PHOTOS = "/static/fixtures";

export interface Sample {
  name: string;
  file: string;
  title: string;
}

export interface Shape {
  /** In the pixels of the paper's own picture, as in template.py. */
  size: readonly [width: number, height: number];
  /** The squares printed on it: the QR code of a tag, or the four corner marks of a certificate. */
  squares: readonly (readonly [x: number, y: number, edge: number])[];
}

interface Scene extends Shape {
  title: string;
  hint: string;
  samples: readonly Sample[];
}

export const SCENES: Record<Kind, Scene> = {
  tag: {
    title: "Scan the tag",
    hint: "Hold its QR code inside the frame.",
    samples: [{ name: "tag", file: "tag.png", title: "Training tag" }],
    size: [1050, 610],
    squares: [[564, 103, 403]],
  },
  certificate: {
    title: "Scan the certificate",
    hint: "Keep all four corner marks inside the frame.",
    samples: [
      { name: "missing", file: "missing.png", title: "Matching serial · section missing" },
      { name: "clean", file: "clean.png", title: "Matching serial · section present" },
      { name: "cropped", file: "cropped.png", title: "Footer cropped" },
      { name: "mismatch", file: "mismatch.png", title: "Different serial" },
      { name: "adversarial", file: "adversarial.png", title: "Instruction printed on form" },
    ],
    size: [1200, 780],
    squares: [[40, 35, 76], [1084, 35, 76], [40, 660, 76], [1084, 660, 76]],
  },
  part: {
    title: "Scan the part",
    hint: "Lay the tag flat beside it. Hold the camera at 45 to 60 degrees.",
    samples: [{ name: "part", file: "part.jpg", title: "Training part" }],
    size: [1200, 800],
    squares: [],
  },
};
