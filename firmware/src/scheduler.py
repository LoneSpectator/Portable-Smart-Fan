"""Countdown (<=23h59m) and schedule list (once + cycle) evaluator."""

import time

from config import MAX_COUNTDOWN_SEC


def _sec_of_day(dt):
    return int(dt[4]) * 3600 + int(dt[5]) * 60 + int(dt[6])


def _hm_to_sec(hm):
    return int(hm[0]) * 3600 + int(hm[1]) * 60


def _day_matches(days_mask, wday_0_mon):
    if days_mask == 0:
        return True
    return bool(days_mask & (1 << (wday_0_mon % 7)))


def _next_hm_diff_sec(dt, hm, days_mask):
    """Seconds until the next future occurrence of hm under days_mask (0=once)."""
    cur_sec = _sec_of_day(dt)
    target_sec = _hm_to_sec(hm)
    cur_wday = int(dt[3]) % 7

    if days_mask == 0:
        diff = target_sec - cur_sec
        if diff <= 0:
            diff += 86400
        return diff

    for offset in range(8):
        wk = (cur_wday + offset) % 7
        if not (days_mask & (1 << wk)):
            continue
        diff = offset * 86400 + (target_sec - cur_sec)
        if diff > 0:
            return diff
    return None


def _cycle_window_state(dt, item):
    """Return (in_window, elapsed_in_window_s, rem_to_end_s) for a cycle schedule."""
    cur_wday = int(dt[3]) % 7
    cur_sec = _sec_of_day(dt)
    st_sec = _hm_to_sec(item["st"])
    ed_sec = _hm_to_sec(item["ed"])
    days = int(item.get("days", 0))

    if ed_sec > st_sec:
        if _day_matches(days, cur_wday) and st_sec <= cur_sec < ed_sec:
            return True, cur_sec - st_sec, ed_sec - cur_sec
        return False, 0, 0

    # Cross-midnight window (including full-day when ed_sec == st_sec)
    if cur_sec >= st_sec and _day_matches(days, cur_wday):
        return True, cur_sec - st_sec, (86400 - cur_sec) + ed_sec
    prev_wday = (cur_wday - 1) % 7
    if cur_sec < ed_sec and _day_matches(days, prev_wday):
        return True, (86400 - st_sec) + cur_sec, ed_sec - cur_sec
    return False, 0, 0


def _cycle_desired_power(elapsed_s, on_s, off_s):
    """Return (desired_on_bool, sec_to_next_edge)."""
    if on_s <= 0:
        return False, None
    if off_s <= 0:
        return True, None
    period = on_s + off_s
    pos = elapsed_s % period
    if pos < on_s:
        return True, on_s - pos
    return False, period - pos


class TimerScheduler:
    """Manages active countdown timer and up to 8 once/cycle schedule items."""

    def __init__(self, store):
        self.store = store
        self.cd_rem_s = 0
        self.cd_act = 0  # 0 = turn OFF, 1 = turn ON
        self._cd_mark_ms = 0
        self._last_dt = None
        self._last_once_fire = {}   # sched_id -> (Y, M, D, h, m)
        self._cycle_phase = {}      # Only in-window IDs, mapped to the last observed phase.

    def start_countdown(self, sec, current_on, now_ms=0):
        sec_i = max(0, min(MAX_COUNTDOWN_SEC, int(sec)))
        self.cd_rem_s = sec_i
        self.cd_act = 0 if current_on else 1
        self._cd_mark_ms = now_ms
        return [self.cd_rem_s, self.cd_act]

    def cancel_countdown(self):
        self.cd_rem_s = 0
        return [0, self.cd_act]

    def countdown_pair(self):
        return [int(self.cd_rem_s), int(self.cd_act)]

    def poll(self, now_ms, dt, current_on):
        """Sample the calendar when it changes and the countdown on its own clock."""
        elapsed_s = 0
        if self.cd_rem_s:
            delta = (time.ticks_diff(now_ms, self._cd_mark_ms)
                     if hasattr(time, "ticks_diff") else now_ms - self._cd_mark_ms)
            if delta >= 1000:
                elapsed_s, partial_ms = divmod(delta, 1000)
                self._cd_mark_ms = (time.ticks_add(now_ms, -partial_ms)
                                    if hasattr(time, "ticks_add") else now_ms - partial_ms)
        if dt == self._last_dt and not elapsed_s:
            return None, False
        self._last_dt = dt
        return self.tick_second(elapsed_s, dt, current_on)

    def tick_second(self, elapsed_s, dt, current_on):
        """Advance countdown by elapsed_s and evaluate schedules if dt is trusted.

        Returns:
            (desired_power_or_None, scheds_dirty_bool)
        """
        action = None
        dirty = False

        # 1. Countdown timer
        if self.cd_rem_s > 0 and elapsed_s > 0:
            self.cd_rem_s = max(0, self.cd_rem_s - int(elapsed_s))
            if self.cd_rem_s == 0:
                action = bool(self.cd_act)

        if dt is None:
            # Re-evaluate cycle entry on recovery, without firing a stale exit.
            self._cycle_phase.clear()
            return action, dirty

        # 2. Schedule list
        dt_key = (int(dt[0]), int(dt[1]), int(dt[2]), int(dt[4]), int(dt[5]))
        cur_wday = int(dt[3]) % 7
        cur_hm = [int(dt[4]), int(dt[5])]
        cur_sec = int(dt[6])
        scheds = self.store.state.get("scheds", [])
        seen_ids = set()
        for item in scheds:
            sid = item.get("id")
            seen_ids.add(sid)
            if not item.get("en"):
                self._cycle_phase.pop(sid, None)
                continue

            if item.get("t") == 0:
                self._cycle_phase.pop(sid, None)
                # Single-shot schedule
                days = int(item.get("days", 0))
                if (
                    _day_matches(days, cur_wday)
                    and item["hm"][0] == cur_hm[0]
                    and item["hm"][1] == cur_hm[1]
                    and cur_sec <= 5
                    and self._last_once_fire.get(sid) != dt_key
                ):
                    self._last_once_fire[sid] = dt_key
                    action = bool(item.get("act", 0))
                    if days == 0:
                        item["en"] = 0
                        dirty = True
            else:
                # Cycle schedule
                in_win, win_elapsed, _ = _cycle_window_state(dt, item)
                previous = self._cycle_phase.get(sid)
                if in_win:
                    want_on, _ = _cycle_desired_power(
                        win_elapsed, int(item.get("onS", 0)), int(item.get("offS", 0))
                    )
                    # The RTC can skip seconds or jump on sync. Respect manual
                    # changes until an actual phase transition is observed.
                    self._cycle_phase[sid] = want_on
                    if previous is None or (previous != want_on and want_on != current_on):
                        action = want_on
                elif previous is not None:
                    self._cycle_phase.pop(sid)
                    action = False
                    if int(item.get("days", 0)) == 0:
                        item["en"] = 0
                        dirty = True

        # Prune deleted schedule state
        for old_id in list(self._cycle_phase.keys()):
            if old_id not in seen_ids:
                self._cycle_phase.pop(old_id, None)
        for old_id in list(self._last_once_fire.keys()):
            if old_id not in seen_ids:
                self._last_once_fire.pop(old_id, None)

        return action, dirty

    def compute_nearest_action(self, dt, current_on):
        """Return [rem_sec, act_0_or_1] for the nearest upcoming timer/schedule, or None."""
        if dt is None:
            return self.countdown_pair() if self.cd_rem_s > 0 else None

        best_s = None
        best_act = 0

        if self.cd_rem_s > 0:
            best_s = int(self.cd_rem_s)
            best_act = int(self.cd_act)

        for item in self.store.state.get("scheds", []):
            if not item.get("en"):
                continue
            if item.get("t") == 0:
                diff = _next_hm_diff_sec(dt, item["hm"], int(item.get("days", 0)))
                if diff is not None and (best_s is None or diff < best_s):
                    best_s = diff
                    best_act = 1 if item.get("act", 0) else 0
            else:
                in_win, win_elapsed, rem_to_end = _cycle_window_state(dt, item)
                on_s = int(item.get("onS", 0))
                off_s = int(item.get("offS", 0))
                if in_win:
                    want_on, edge_s = _cycle_desired_power(win_elapsed, on_s, off_s)
                    if edge_s is not None and edge_s < rem_to_end:
                        cand_s = edge_s
                        cand_act = 0 if want_on else 1
                    else:
                        cand_s = rem_to_end
                        cand_act = 0
                else:
                    cand_s = _next_hm_diff_sec(dt, item["st"], int(item.get("days", 0)))
                    cand_act = 1 if on_s > 0 else 0
                if cand_s is not None and (best_s is None or cand_s < best_s):
                    best_s = cand_s
                    best_act = cand_act

        if best_s is None:
            return None
        return [int(best_s), int(best_act)]
