"""The four observers (A-D): each reads a session transcript and flags one dynamic.

window builds the numbered transcript an observer reads, prompt builds its
system prompt from data/observers, run asks Claude, and check scores an answer
against a test's answer key. cuemvp.observer_export writes the transcript.
"""
