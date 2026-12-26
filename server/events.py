"""Quick Match: the races on offer.

The game asks for a list of event folders and shows folder 8, then for that
folder's races ("game parameters") as XML of its own kind. Its reader is the
script GameParameterUtilImpl.ad: numbers and words are in value="...", a
course in label="...", texts by language. What is left out keeps its default.
"""
from xml.sax.saxutils import escape

QUICK_MATCH = 8     # the folder GT6's Quick Match opens (OnlineEventRoot.ad:339)
FIRST_EVENT = 800001
LANGUAGES = "JP US GB FR IT DE ES PT RU PL EL KR CZ HU TW BP MS NL TR".split()

# Each: course label, laps, title. The courses are on every disc. One the game
# does not know becomes Tsukuba.
RACES = [
    ("highspeedring", 2, "High Speed Ring"),
    ("mini", 3, "Autumn Ring Mini"),
    ("tsukuba", 3, "Tsukuba Circuit"),
    ("deepforest", 2, "Deep Forest Raceway"),
    ("daytona", 3, "Daytona International Speedway"),
]


def texts(tag, words):
    return f"<{tag}>" + "".join(f"<{c}>{escape(words)}</{c}>" for c in LANGUAGES) + f"</{tag}>"


def values(tag, **kw):
    return f"<{tag}>" + "".join(f'<{k} value="{v}"/>' for k, v in kw.items()) + f"</{tag}>"


def folder_list():
    ids = ",".join(str(FIRST_EVENT + i) for i in range(len(RACES)))
    return (f"<event_list><event><id>{QUICK_MATCH}</id>" + texts("title", "Quick Match") +
            texts("one_line_title", "Quick Match") + texts("description", "Races with whoever is on this server.") +
            "<begin_date>2013-12-06T00:00:00Z</begin_date><end_date>2099-12-31T00:00:00Z</end_date>"
            f"<event_type>0</event_type><event_id_list>{ids}</event_id_list></event></event_list>")


def folder(number):
    """The races of a folder, or None."""
    if number != QUICK_MATCH:
        return None
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<xml><GameParameter version="112">',
           f'<folder_id value="{QUICK_MATCH}"/><events>']
    for i, (course, laps, title) in enumerate(RACES):
        said = f"{laps} laps with whoever is on this server."
        out.append(f'<event><event_id value="{FIRST_EVENT + i}"/><game_mode value="ONLINE_BATTLE"/>'
                   "<information>" + texts("title", title) + texts("one_line_title", title) + texts("description", said) +
                   "</information>" + values("regulation", kart_permitted=-1) +
                   f'<track><course_code label="{course}"/></track>' +
                   values("race", complete_type="BYLAPS", race_limit_laps=laps, start_type="GRID",
                          entry_max=16, racers_max=16) + "</event>")
    out.append("</events>" + values("online_room", room_type="QUICK_MATCH", room_max=16, racer_max=16) +
               "</GameParameter></xml>")
    return "".join(out).encode()
