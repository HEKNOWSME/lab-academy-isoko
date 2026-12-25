"""
Infrastructure as code in small (Lab 11 of the course): what we want, what we remember, and what is really there.

    code   {"group.data": {"network": "@network.main", ...}}         what we want; "@name" points to another thing
    state  {"group.data": {"id": "sg-103", "values": {...}}}         what the last run built, and its id in the cloud
    world  {"sg-103": {"network": "net-100", ...}}                   the real things; the cloud knows only ids
    fixed  {"group": ["network", "description"]}                     what cannot change in a living thing of this kind

Real tools do the same with more care: values that are known only after a step, many steps at once, and errors in the middle.
"""


def points_to(values):
    """The names of all things that these values need."""
    if isinstance(values, str):
        return {values[1:]} if values.startswith("@") else set()
    if isinstance(values, dict):
        values = values.values()
    return {name for value in values for name in points_to(value)} if hasattr(values, "__iter__") else set()


def translate(values, words):
    """The same values with other names inside: ids for names, or names for ids."""
    if isinstance(values, dict):
        return {key: translate(value, words) for key, value in values.items()}
    if isinstance(values, list):
        return [translate(value, words) for value in values]
    return words.get(values, values) if isinstance(values, str) else values


def refresh(state, world):
    """Look at the real things. Return the state as it is now; a thing that somebody deleted is not in it any more."""
    names = {thing["id"]: "@" + name for name, thing in state.items()}
    return {name: {"id": thing["id"], "values": translate(world[thing["id"]], names)} for name, thing in state.items() if thing["id"] in world}


def plan(code, state, fixed, moved={}):  # noqa: B006
    """A list of (action, name, why). `moved` says {old name: new name}: the same thing, only with another name."""
    state = {moved.get(name, name): thing for name, thing in state.items()}
    steps = []
    for name in sorted(code.keys() | state.keys()):
        if name not in state:
            steps.append(("create", name, "in the code, not in the state"))
        elif name not in code:
            steps.append(("destroy", name, "in the state, not in the code"))
        else:
            want, have = code[name], state[name]["values"]
            other = sorted(key for key in want.keys() | have.keys() if want.get(key) != have.get(key))
            if other:
                hard = [key for key in other if key in fixed.get(name.split(".")[0], [])]
                steps.append(("replace" if hard else "change", name, ", ".join(hard or other)))
    return steps


def refuse(steps, keep):
    """The steps that delete something on the list `keep`. Like prevent_destroy, the list belongs to the new code."""
    return [name for action, name, _ in steps if action in ("destroy", "replace") and name in keep]


def waves(code):
    """Groups of things that can be built at the same moment: everything that they need is in an earlier group."""
    needs, done, groups = {name: points_to(values) for name, values in code.items()}, set(), []
    while len(done) < len(code):
        ready = sorted(name for name in needs if name not in done and needs[name] <= done)
        if not ready:
            raise ValueError("a circle: " + ", ".join(sorted(needs.keys() - done)))
        groups.append(ready)
        done.update(ready)
    return groups
