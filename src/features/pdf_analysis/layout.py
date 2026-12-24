"""Bounded geometric observations, not semantic layout reconstruction."""
import math


def intersection(a, b):
    box = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return box if box[2] > box[0] and box[3] > box[1] else None


def area(box):
    return max(0, box[2]-box[0]) * max(0, box[3]-box[1])


def union_area(boxes):
    # Called for at most the configured number of image rectangles.
    xs = sorted({x for b in boxes for x in (b[0], b[2])})
    total = 0
    for left, right in zip(xs, xs[1:]):
        intervals = sorted((b[1], b[3]) for b in boxes if b[0] < right and b[2] > left)
        covered = 0
        end = -math.inf
        for top, bottom in intervals:
            covered += max(0, bottom-max(top, end))
            end = max(end, bottom)
        total += covered*(right-left)
    return total
