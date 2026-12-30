#!/usr/bin/python3
"""Guards for the shared UI primitives of the Spaced Update front end.

add_style, make_label and make_scroller (src/spaced-update.py:372) are the
whole theming surface of the app: a user-facing Spaced app takes its colours
from the desktop theme, so the CSS classes these helpers set are what the
theme sees. A word-boundary grep over tests/ showed zero refs for all three
names before this file, so nothing pinned their contract. These cases are
offline: widgets are constructed but never shown or run. Constructing a
widget needs a display connection (headless, GtkStyleContext creation
aborts), so the classes carry the same GTK display guard as
tests/test_update_reliability.py:424 and run under the gate's xvfb-run.
"""
import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "src" / "spaced-update.py"
SPEC = importlib.util.spec_from_file_location("spaced_update", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk


@unittest.skipUnless(Gtk.init_check()[0], "GTK display required")
class AddStyleTests(unittest.TestCase):
    def test_returns_same_widget_and_adds_every_class(self):
        box = Gtk.Box()
        returned = MODULE.add_style(box, "a", "b")
        self.assertIs(returned, box)
        classes = box.get_style_context().list_classes()
        self.assertIn("a", classes)
        self.assertIn("b", classes)


@unittest.skipUnless(Gtk.init_check()[0], "GTK display required")
class MakeLabelTests(unittest.TestCase):
    def test_label_is_left_aligned_unselected_and_unwrapped_by_default(self):
        label = MODULE.make_label()
        self.assertEqual(label.get_xalign(), 0.0)
        self.assertFalse(label.get_selectable())
        self.assertFalse(label.get_line_wrap())

    def test_wrap_kw_wraps_only_when_given(self):
        self.assertTrue(MODULE.make_label(wrap=True).get_line_wrap())

    def test_css_class_is_applied_when_given(self):
        classes = MODULE.make_label("kind", css_class="spaced-kind").get_style_context().list_classes()
        self.assertIn("spaced-kind", classes)

    def test_plain_label_carries_no_classes(self):
        self.assertEqual(MODULE.make_label().get_style_context().list_classes(), [])

    def test_default_text_is_empty(self):
        self.assertEqual(MODULE.make_label().get_text(), "")
        self.assertEqual(MODULE.make_label("hi").get_text(), "hi")


@unittest.skipUnless(Gtk.init_check()[0], "GTK display required")
class MakeScrollerTests(unittest.TestCase):
    def test_both_scrollbar_policies_are_automatic(self):
        policy = MODULE.make_scroller(Gtk.Box()).get_policy()
        self.assertEqual(policy.hscrollbar_policy, Gtk.PolicyType.AUTOMATIC)
        self.assertEqual(policy.vscrollbar_policy, Gtk.PolicyType.AUTOMATIC)

    def test_overlay_scrolling_is_off(self):
        # GTK3's own default is True; the app pins it off.
        self.assertFalse(MODULE.make_scroller(Gtk.Box()).get_overlay_scrolling())

    def test_scroller_expands_both_ways(self):
        scroller = MODULE.make_scroller(Gtk.Box())
        self.assertTrue(scroller.get_hexpand())
        self.assertTrue(scroller.get_vexpand())

    def test_min_content_height_from_truthy_min_height(self):
        self.assertEqual(MODULE.make_scroller(Gtk.Box(), 240).get_min_content_height(), 240)

    def test_default_min_content_height_when_min_height_falsy(self):
        self.assertEqual(MODULE.make_scroller(Gtk.Box(), 0).get_min_content_height(), -1)

    def test_non_scrollable_child_is_wrapped_in_a_viewport(self):
        # Gtk.Box is not Gtk.Scrollable, so ScrolledWindow.add() wraps it:
        # get_child() is the Viewport, and the box is the viewport's child.
        box = Gtk.Box()
        scroller = MODULE.make_scroller(box)
        viewport = scroller.get_child()
        self.assertIsInstance(viewport, Gtk.Viewport)
        self.assertIsNot(viewport, box)
        self.assertIs(viewport.get_child(), box)


if __name__ == "__main__":
    unittest.main()
