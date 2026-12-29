import type { Box } from "./protocol";

/** Largest size with the same shape whose longest side fits the limit. Never enlarges. */
export function fitWithin(width: number, height: number, longestSide: number) {
  const scale = Math.min(1, longestSide / Math.max(width, height));
  return { width: Math.round(width * scale), height: Math.round(height * scale) };
}

/** Whether two pictures have the same shape. They do not just after a phone is turned. */
export function sameShape(
  a: { width: number; height: number },
  b: { width: number; height: number },
) {
  return Math.abs((a.width * b.height) / (a.height * b.width) - 1) < 0.02;
}

/**
 * Place a 0..1 box as percentages of the overlay. The overlay always has the video's exact shape
 * and position, so boxes stay aligned at any size without being recalculated.
 */
export function boxStyle([left, top, right, bottom]: Box) {
  const percent = (value: number) => `${+(value * 100).toFixed(3)}%`;
  return {
    left: percent(left),
    top: percent(top),
    width: percent(right - left),
    height: percent(bottom - top),
  };
}
