"""tendr internals. The entry point is ../tendr.py.

Modules are layered, each importing only from the ones before it:
base -> process -> terminal -> sessions -> jobs -> restart -> auto.
"""
