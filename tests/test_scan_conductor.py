"""The shared channel pool: no two radios on one channel, every channel in its turn, nothing stuck."""

import random

import pytest

from qmradio.conductor import BUSY_LIMIT, MAX_AGE, MAX_SLICE, SLICE_SECONDS, Conductor, band, usual

G2 = [2412 + 5 * n for n in range(11)]
G5 = [5180, 5200, 5220, 5240, 5745, 5765, 5785, 5805, 5825]
DFS = [5000 + 5 * c for c in (*range(52, 65, 4), *range(100, 145, 4))]
G6 = [5955 + 20 * n for n in range(59)]
SILENT = set(DFS) | set(G6)
ALL = G2 + G5 + DFS + G6


def able(freqs):
    return {f: {"passive": f in SILENT} for f in freqs}


def drive(conductor, radios, seconds, *, yields=lambda f: 0, fails=lambda name, f: False, check=None, ears=None,
          heard=lambda name, f: 0, stuck=lambda name, now: False, who=None):
    """Runs the radios on a made-up clock. Returns when each channel was visited."""
    for name, freqs in radios.items():
        conductor.set_radio(name, able(freqs), ears=(ears or {}).get(name, 1.0))
    free, pending, visits = dict.fromkeys(radios, 0.0), {}, {}
    while min(free.values()) < seconds:
        name = min(free, key=free.get)
        now = free[name]
        if stuck(name, now):
            free[name] = now + 1
            continue
        if name in pending:
            piece = pending.pop(name)
            bad = any(fails(name, f) for f in piece.freqs)
            conductor.done(piece, now, ok=not bad, new={f: yields(f) for f in piece.freqs},
                           heard={f: heard(name, f) for f in piece.freqs})
            if not bad:
                for f in piece.freqs:
                    visits.setdefault(f, []).append(now)
                    if who is not None:
                        who.append((now, name, f))
        piece = conductor.next(name, now)
        if piece is None:
            free[name] = now + 0.1
            continue
        busy = [f for other in pending.values() if now - other.began < BUSY_LIMIT for f in other.freqs]
        assert not set(busy) & set(piece.freqs), "two radios on one channel"
        if check:
            check(piece)
        pending[name] = piece
        free[name] = now + .08 + sum(.125 if f in SILENT else .07 for f in piece.freqs)
    return visits


def worst_gap(visits, freqs, end):
    return max(max(b - a for a, b in zip([0.0] + visits[f], visits[f] + [end])) for f in freqs)


@pytest.mark.parametrize("radios", [
    {"a": ALL}, {"a": ALL, "b": ALL}, {"a": ALL, "b": ALL, "c": ALL, "d": ALL}, {"in": G2, "usb": ALL},
    {"in": G2 + G5 + DFS, "usb": ALL, "old": G2}])
def test_every_channel_comes_round_and_none_is_visited_twice_at_once(radios):
    visits = drive(Conductor(), radios, 300)
    assert set(visits) == set(ALL)
    assert worst_gap(visits, ALL, 300) < MAX_AGE * 1.15


def test_every_channel_is_heard_soon_after_the_start():
    visits = drive(Conductor(), {"a": ALL}, 40)
    assert max(v[0] for v in visits.values()) < 25
    assert max(visits[f][0] for f in (2412, 2437, 2462)) < 2


def test_busy_channels_come_round_every_few_seconds():
    visits = drive(Conductor(), {"a": ALL}, 200)
    gap = {f: 200 / len(visits[f]) for f in visits}
    assert gap[2437] < 4 and gap[5180] < 6
    assert gap[2437] < gap[5500] / 2


def test_a_channel_that_yields_is_visited_more():
    lively = drive(Conductor(), {"a": ALL}, 240, yields=lambda f: 6 if f == 5560 else 0)
    quiet = drive(Conductor(), {"a": ALL}, 240)
    assert len(lively[5560]) > 2 * len(quiet[5560])


def test_slices_keep_6_ghz_apart_and_say_when_nothing_may_be_sent():
    def check(piece):
        assert 0 < len(piece.freqs) <= MAX_SLICE
        assert len({band(f) == "6" for f in piece.freqs}) == 1
        assert piece.passive == all(f in SILENT for f in piece.freqs)
        assert sum(.125 if f in SILENT else .07 for f in piece.freqs) < SLICE_SECONDS
    drive(Conductor(), {"a": ALL, "b": G2 + G5}, 60, check=check)


def found_in(conductor, start, seconds=240, speed=13.0, active=.06, passive=.11, seed=3):
    """The share of access points heard by one radio that needs `start` seconds to begin a scan, on a made-up street."""
    rng, now, heard = random.Random(seed), 0.0, set()
    weights, freqs = [usual(f) for f in ALL], ALL
    points = []
    for number in range(int(seconds * speed / 4)):
        freq = rng.choices(freqs, weights)[0]
        reach = rng.uniform(25, 75) * {"2.4": 1, "5": .7, "6": .5}[band(freq)]
        points.append((number, freq, number * 4 - reach, number * 4 + reach))
    conductor.set_radio("a", able(ALL))
    while now < seconds:
        piece = conductor.next("a", now)
        at, fresh = now + start, {}
        for freq in sorted(piece.freqs, key=lambda f: f):
            at += passive if freq in SILENT else active
            for number, where, begins, ends in points:
                if where == freq and number not in heard and begins < at * speed < ends:
                    heard.add(number)
                    fresh[freq] = fresh.get(freq, 0) + 1
        now = at
        conductor.done(piece, now, new=fresh)
    passed = [p for p in points if p[2] < seconds * speed]
    return len(heard) / len(passed)


def sizes(start, seconds=120):
    c, now, found = Conductor(), 0.0, []
    c.set_radio("a", able(ALL))
    while now < seconds:
        piece = c.next("a", now)
        found.append(len(piece.freqs))
        now += start + sum(.11 if f in SILENT else .06 for f in piece.freqs)
        c.done(piece, now)
    return sum(found[len(found) // 2:]) / len(found[len(found) // 2:])


def test_a_radio_that_is_slow_to_start_a_scan_takes_more_channels_at_once():
    assert sizes(.05) < 9 < 12 < sizes(.6)


def test_a_slow_start_costs_few_networks():
    quick, slow = found_in(Conductor(), .05), found_in(Conductor(), .6)
    assert quick > .7 and slow > .6, (quick, slow)


def test_a_scan_that_hung_is_soon_forgotten():
    c, now = Conductor(), 0.0
    c.set_radio("a", able(ALL))
    for number in range(40):
        piece = c.next("a", now)
        now += 11.0 if number == 20 else .05 + sum(.11 if f in SILENT else .06 for f in piece.freqs)
        c.done(piece, now)
    assert c.status(now)["radios"]["a"]["start_ms"] < 200


def test_the_cost_of_a_scan_is_learned():
    c, now = Conductor(), 0.0
    c.set_radio("a", able(ALL))
    for _ in range(150):
        piece = c.next("a", now)
        now += .35 + sum(.14 if f in SILENT else .05 for f in piece.freqs)
        c.done(piece, now)
    found = c.status(now)["radios"]["a"]
    assert abs(found["start_ms"] - 350) < 60
    assert abs(found["channel_ms"]["active"] - 50) < 12 and abs(found["channel_ms"]["passive"] - 140) < 12


def test_a_fast_road_brings_the_busy_channels_round_sooner():
    visits = {}
    for seconds in (4, 60):
        c = Conductor()
        c.pace(seconds)
        visits[seconds] = drive(c, {"a": ALL}, 240)
    for busy in (2412, 2437, 2462):
        assert len(visits[4][busy]) > 1.2 * len(visits[60][busy])
    assert set(visits[4]) == set(ALL)
    c.pace(0)
    assert c.stay == 3.0
    c.pace(1e9)
    assert c.stay == 90.0


def test_one_bad_channel_stops_neither_the_radio_nor_the_rest():
    visits = drive(Conductor(), {"a": ALL}, 240, fails=lambda name, f: f == 5260)
    assert 5260 not in visits and set(visits) == set(ALL) - {5260}
    assert worst_gap(visits, set(ALL) - set(DFS), 240) < MAX_AGE * 1.3


def test_what_one_radio_cannot_do_another_does():
    visits = drive(Conductor(), {"a": ALL, "b": ALL}, 120, fails=lambda name, f: name == "a" and band(f) == "6")
    assert set(G6) <= set(visits)


def test_plugging_in_and_pulling_out():
    c = Conductor()
    c.set_radio("a", able(ALL))
    first = c.next("a", 0.0)
    c.set_radio("b", able(ALL), now=0.1)
    second = c.next("b", 0.1)
    assert not set(first.freqs) & set(second.freqs)
    c.remove_radio("a", 0.2)
    assert c.done(first, 0.5) is False
    assert c.done(second, 0.6)
    assert set(first.freqs) <= set(c.channels)
    assert set(c.next("b", 0.7).freqs) & set(first.freqs), "the channels it left behind are due"
    c.remove_radio("b")
    assert not c.channels and c.next("b", 1.0) is None


def test_country_change_adds_channels_at_once():
    c = Conductor()
    c.set_radio("a", able(G2))
    for n in range(5):
        c.done(c.next("a", n), n + .9)
    c.set_radio("a", able(G2 + G6), now=5.0)
    assert band(c.next("a", 5.0).freqs[0]) == "6"


def test_hint_brings_a_channel_forward():
    c = Conductor()
    now = 0.0
    c.set_radio("a", able(ALL))
    while now < 30:
        piece = c.next("a", now)
        now += .1 + .1 * len(piece.freqs)
        c.done(piece, now)
    late = min((r for r in c.status(now)["channels"] if r["band"] == "6" and r["age"] > 11), key=lambda r: r["age"])
    c.hint({late["freq"]: 2}, now)
    assert late["freq"] in c.next("a", now).freqs


def test_a_named_access_point_is_looked_for_within_seconds():
    def waited(named):
        c, now, told = Conductor(), 0.0, None
        c.set_radio("a", able(ALL))
        while now < 100:
            piece = c.next("a", now)
            now += .1 + .1 * len(piece.freqs)
            c.done(piece, now)
            if told is None and now > 20 and 6975 in piece.freqs:
                told = now + 11
            elif told is not None and now > told and 6975 in piece.freqs:
                return now - told
            if told is not None and now >= told:
                c.hint({6975: named} if named else {}, now)
        return 100.0
    assert waited(1) < 6 < 20 < waited(0)


def test_covered_channels_wait_longer():
    alone = drive(Conductor(), {"a": ALL}, 120)
    c = Conductor()
    c.cover([2437], 0.0)
    c.set_radio("a", able(ALL))
    c.cover([2437], 0.0, 1e6)
    covered = drive(c, {"a": ALL}, 120)
    assert len(covered[2437]) < .8 * len(alone[2437])


def test_duty_leaves_a_radio_time_for_its_connection():
    c = Conductor()
    c.set_radio("a", able(G2), duty=.5)
    piece = c.next("a", 0.0)
    c.done(piece, 1.0)
    assert c.next("a", 1.5) is None
    assert c.next("a", 2.1) is not None


def test_status_is_what_the_screen_needs():
    c = Conductor()
    c.set_radio("a", able(ALL))
    piece = c.next("a", 0.0)
    c.done(piece, .8, heard={piece.freqs[0]: 3}, new={piece.freqs[0]: 2})
    now = c.next("a", .8)
    s = c.status(1.0)
    assert set(s["bands"]) == {"2.4", "5", "6"} and s["bands"]["6"]["channels"] == 59
    assert s["bands"][piece.band]["networks"] == 2
    assert s["radios"]["a"]["freqs"] == [f for f in now.freqs if band(f) == now.band]


def test_the_screen_follows_a_radio_from_band_to_band():
    c = Conductor()
    c.set_radio("a", able([2412, 2437, 5180, 5200]))
    c.hint(dict.fromkeys((2412, 2437, 5180, 5200), 50), 0.0)
    piece = c.next("a", 0.0)
    assert piece.freqs == (2412, 2437, 5180, 5200)
    assert [c.status(now)["radios"]["a"]["freqs"] for now in (0.0, .25, .30, 9.0)] == \
        [[2412, 2437]] * 2 + [[5180, 5200]] * 2
    c.done(piece, .5)
    found = c.status(.5)["radios"]["a"]
    assert found["freqs"] == [] and found["last"] == [5180, 5200]


def test_random_events_never_break_the_rule():
    rng, c, now = random.Random(5), Conductor(), 0.0
    out = {}
    for _ in range(6000):
        now += rng.random() * .3
        name = rng.choice("abcd")
        what = rng.random()
        if what < .03:
            c.remove_radio(name, now)
            out.pop(name, None)
        elif what < .1 and name not in out:      # a radio reads its channels between two slices
            c.set_radio(name, able(rng.sample(ALL, rng.randint(1, len(ALL)))), now=now)
        elif name in out:
            c.done(out.pop(name), now, ok=rng.random() > .1, new={rng.choice(ALL): 1})
        else:
            piece = c.next(name, now)
            if piece:
                assert not {f for p in out.values() if now - p.began < 30 for f in p.freqs} & set(piece.freqs)
                out[name] = piece


def test_a_busy_radio_blames_no_channel():
    c = Conductor()
    c.set_radio("a", able(G2))
    piece = c.next("a", 0.0)
    assert c.done(piece, .1, ok=False, blame=False)
    state = c.status(.1)["radios"]["a"]
    assert state["failures"] == 1 and state["waiting"] == [] and state["slices"] == 0
    assert c.next("a", .1).freqs == piece.freqs, "nothing was heard, so the same channels are still the most overdue"


def test_a_refused_slice_is_halved_until_one_channel_stands_alone():
    c, now, sizes = Conductor(), 0.0, []
    c.set_radio("a", able(G2))
    while not c.status(now)["radios"]["a"]["waiting"]:
        piece = c.next("a", now)
        sizes.append(len(piece.freqs))
        now += .1
        c.done(piece, now, ok=False)
        assert len(sizes) < 50
    assert sizes[0] > 2 and sizes[-1] == 1
    alone = piece.freqs[0]
    assert alone not in c.next("a", now).freqs
    c.remove_radio("a", now)
    c.set_radio("a", able([alone]), now=now)
    assert c.next("a", now).freqs == (alone,), "a radio that comes back starts afresh"


def test_a_slice_is_reported_back_once():
    c = Conductor()
    c.set_radio("a", able(G2))
    piece = c.next("a", 0.0)
    assert c.done(piece, .5) and c.done(piece, .6) is False


def test_a_channel_still_on_the_air_is_not_given_to_another_radio():
    c = Conductor()
    c.set_radio("a", able([5180]))
    assert c.next("a", 0.0).freqs == (5180,)
    c.set_radio("a", able([2412]), now=.1)
    c.set_radio("b", able([5180]), now=.2)
    assert c.next("b", .2) is None


def test_the_last_slice_stays_known_while_a_radio_rests():
    c = Conductor()
    c.set_radio("a", {2412: {}, 2437: {}}, duty=0.5)
    piece = c.next("a", 0.0)
    c.done(piece, 1.0, seconds=1.0)
    assert c.next("a", 1.5) is None
    radio = c.status(1.5)["radios"]["a"]
    assert radio["freqs"] == [] and radio["last"] == list(piece.freqs)


POPULAR = [2412, 2437, 2462, 5180, 5745]
NEAR = G2 + G5 + DFS


def loud(strength):
    """How many networks a radio hears on a channel, by how well it hears."""
    return lambda name, f: round(strength[name] * (12 if f in POPULAR else 4 if f in NEAR else 1))


def share(who, name, freqs, since=0):
    visits = [radio for at, radio, f in who if f in freqs and at >= since]
    return visits.count(name) / len(visits)


@pytest.mark.parametrize("pace, most", [(3.6, .7), (7, .8), (60, .8)])      # on a fast road they need some help
def test_the_best_ears_get_the_popular_channels(pace, most):
    c, who = Conductor(), []
    c.pace(pace)
    visits = drive(c, {"built-in": NEAR, "usb": ALL}, 240, ears={"built-in": .55}, who=who,
                   heard=loud({"built-in": .5, "usb": 1}))
    assert share(who, "usb", POPULAR) > most and share(who, "built-in", [f for f in NEAR if f not in POPULAR]) > .3
    assert set(visits) == set(ALL) and worst_gap(visits, ALL, 240) < MAX_AGE * 1.15
    assert worst_gap(visits, POPULAR, 240) < 8


def test_radios_that_hear_alike_share_the_popular_channels():
    c, who = Conductor(), []
    c.pace(7)
    drive(c, {"built-in": NEAR, "usb": ALL}, 240, ears={"built-in": .55}, who=who, heard=loud({"built-in": 1, "usb": 1}))
    assert share(who, "built-in", POPULAR, 60) > .4
    assert c.status(240)["radios"]["built-in"]["ears"] > .85


def test_who_hears_better_is_measured_not_believed():
    c, who = Conductor(), []
    c.pace(7)
    drive(c, {"built-in": NEAR, "usb": ALL}, 240, ears={"built-in": .55}, who=who,
          heard=loud({"built-in": 1, "usb": .3}))
    assert share(who, "built-in", POPULAR, 120) > .7
    assert c.status(240)["radios"]["usb"]["ears"] < .6


def test_when_the_best_ears_hang_another_radio_takes_over():
    c, who = Conductor(), []
    c.pace(7)
    drive(c, {"built-in": NEAR, "usb": ALL}, 120, ears={"built-in": .55}, who=who,
          heard=loud({"built-in": .5, "usb": 1}), stuck=lambda name, now: name == "usb" and now > 60)
    times = {f: [at for at, _, seen in who if seen == f and at > 62] for f in POPULAR}
    # Whatever the stuck radio still holds comes back after BUSY_LIMIT.
    assert all(len(found) >= 5 for found in times.values())
    assert max(b - a for found in times.values() for a, b in zip(found, found[1:])) < 20


def test_a_weak_radio_leaves_work_for_a_good_one():
    c = Conductor()
    for name, ears in (("weak", .5), ("good", 1)):
        c.set_radio(name, able([2437]), ears=ears)
    channel = c.channels[2437]
    for name, left in (("good", 0), ("weak", 5)):
        c.done(c.next(name, 100), 100.1)
        late, worth = c._worth(channel, 1, 100.1)
        assert (worth > 0) is bool(left)
        channel.clear = channel.last = channel.best = None


def test_a_lone_radio_is_the_best_there_is():
    plain, weak = Conductor(), Conductor()
    same = [drive(c, {"a": NEAR}, 60, ears={"a": ears}) for c, ears in ((plain, 1), (weak, .55))]
    assert same[0] == same[1]
