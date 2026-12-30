"""PODCAST: qué hace cada acción del registro común (`actions/podcast.py`) y su historial. Lo común es lo de VIDEO (`video_actions`)."""
from __future__ import annotations

import video_actions as VA
from actions import bind as AB
from actions import podcast as A
from actions import registry as R


class RecipeHistory(VA.RecipeHistory):
    WHAT = "el podcast"


def handlers(v) -> dict:
    same = VA.handlers(v)

    def talk(fn):
        return lambda: fn() if v.pod.has() and v.pod.work is None else v.say(VA.NO_TALK)
    return {**{f"podcast.{k}": same[f"video.{k}"] for k in ("file.new", *A.SAME)},
            "podcast.talk.setup": v.pod.setup, "podcast.talk.accept": talk(v.pod.accept), "podcast.talk.accept_all": talk(v.pod.accept_all),
            "podcast.talk.propose": talk(v.pod.propose), "podcast.talk.quiet": talk(lambda: v.pod.strike(None)), "podcast.talk.montar": talk(v.to_montar)}


def attach(view) -> None:
    import podcast
    if podcast.on():
        R.load_builtin()
        AB.bind("ws:podcast", handlers(view), history=RecipeHistory(view))
