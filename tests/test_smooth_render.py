"""A large shape is scaled band by band, and the registries of canvas items stay small."""

import unittest
from unittest.mock import patch

from room_ac_control import smooth

# A card the size of the dashboard's: bigger than the limit, so it is drawn in bands.
CARD = [["rounded", [1.0, 1.0, 321.0, 401.0], {"fill": "#FFFFFF", "outline": "#E3E8EE", "radius": 22, "width": 1.5}]]
EXTENT = (0, 0, 322, 402)
# The rounded corners fade out over the radius plus the outline's width and scaling.
FADED = 30


def render(limit, ops=CARD, extent=EXTENT):
    with patch.object(smooth, "SUPERSAMPLED_LIMIT", limit):
        return smooth._render(ops, *extent)


class BandTests(unittest.TestCase):
    def test_a_large_shape_is_drawn_in_bands_that_join_without_a_seam(self):
        whole = render(1 << 40)  # One picture, the way a small shape is drawn.
        banded = render(4 * 1024 * 1024)
        self.assertEqual(whole.size, banded.size)
        width, height = whole.size
        self.assertGreater(height, 2 * smooth.BAND_ROWS)  # Several bands, not one.
        for top in range(FADED, height - FADED):
            self.assertEqual(
                whole.crop((0, top, width, top + 1)).tobytes(),
                banded.crop((0, top, width, top + 1)).tobytes(),
                f"row {top}",
            )

    def test_a_shape_below_the_limit_is_drawn_in_one_picture(self):
        small = [["rounded", [0.0, 0.0, 20.0, 20.0], {"fill": "#FFFFFF", "radius": 4}]]
        self.assertEqual(
            render(4 * 1024 * 1024, small, (0, 0, 21, 21)).tobytes(),
            render(1 << 40, small, (0, 0, 21, 21)).tobytes(),
        )

    def test_a_banded_shape_keeps_its_edges_and_transparency(self):
        image = render(4 * 1024 * 1024)
        self.assertEqual(image.mode, "RGBA")
        self.assertEqual(image.getpixel((0, 0))[3], 0)  # Outside the rounded corner.
        self.assertEqual(image.getpixel((161, 201))[:3], (255, 255, 255))  # The card itself.


class FakeCanvas:
    """A canvas that only remembers which item ids are still alive."""

    def __init__(self, alive=()):
        self.alive = set(alive)

    def find_all(self):
        return tuple(self.alive)


class PruneTests(unittest.TestCase):
    def test_registries_stay_bounded_by_the_ids_that_were_deleted(self):
        canvas, registry = FakeCanvas(), {}
        for item in range(1, 2000):
            canvas.alive = {item}
            registry[item] = ["line", [0.0, 0.0, 1.0, 1.0], {}]
            smooth._prune(canvas, registry)
        self.assertLessEqual(len(registry), smooth.PRUNE_LIMIT)
        self.assertIn(1999, registry)  # The item on the canvas keeps its shapes.
        self.assertNotIn(1, registry)  # An item deleted long ago does not.

    def test_the_shapes_of_an_item_on_the_canvas_are_kept(self):
        canvas, registry = FakeCanvas({1, 2, 3}), {}
        for item in (1, 2, 3):
            registry[item] = ["line", [], {}]
        for item in range(4, 2000):
            registry[item] = ["line", [], {}]
            smooth._prune(canvas, registry)
        self.assertEqual([item for item in (1, 2, 3) if item in registry], [1, 2, 3])
        self.assertLessEqual(len(registry), smooth.PRUNE_LIMIT)

    def test_a_canvas_full_of_items_does_not_prune_on_every_draw(self):
        canvas, registry = FakeCanvas(range(1, 900)), {}
        for item in range(1, 900):
            registry[item] = ["line", [], {}]
        smooth._prune(canvas, registry)
        self.assertEqual(len(registry), 899)  # Nothing was deleted, so nothing is dropped.
        self.assertGreater(canvas.__dict__["smooth_prune"], len(registry))


if __name__ == "__main__":
    unittest.main()
