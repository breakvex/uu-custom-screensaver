"""Display identity for the Qt-only macOS preview."""

from collections import Counter


def qt_display_ids(screens):
    groups = []
    for screen in screens:
        name = screen.model() or screen.name() or "显示器"
        serial = screen.serialNumber().strip()
        identity = f"qt:{screen.manufacturer()}:{name}:{serial}"
        groups.append((screen, name, identity))
    counts = Counter(identity for _, _, identity in groups)
    names = Counter(name for _, name, _ in groups)
    seen_ids, seen_names = Counter(), Counter()
    displays = []
    for screen, name, identity in sorted(groups, key=lambda item: item[0].geometry().getRect()[:2]):
        seen_ids[identity] += 1
        seen_names[name] += 1
        key = f"{identity}:{seen_ids[identity]}" if counts[identity] > 1 else identity
        label = f"{name} ({seen_names[name]})" if names[name] > 1 else name
        displays.append((screen, key, label))
    return displays
