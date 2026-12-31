#!/usr/bin/env python3
"""
siri_nav_core.py — 100% Free, Open-Source ROS-Compatible Autonomous Navigation,
A* Dynamic Path Planner & 3-Zone Obstacle Avoidance Engine for Robot Siri.

Features:
- 2D Occupancy Grid Map (24x16) of Siridevi Hotel (Kitchen, Bar, Table 1 .. Table 8)
- Real-time A* shortest-path planning & dynamic obstacle re-planning (D*-Lite style)
- 3-Zone (Left / Center / Right) Obstacle Avoidance from Phone Camera Vision + ESP32 Ultrasonic/LiDAR
- Automatic Optional ROS2 (rclpy) Bridge (/cmd_vel Twist & /scan LaserScan) when ROS2 is installed
"""

import heapq
import math
import threading
import time
from typing import Callable


GRID_W = 24
GRID_H = 16

# Coordinates (x, y) on the 24x16 hotel floor grid for Kitchen, Bar, and Tables 1..8
STATION_COORDS = {
    "Kitchen": (2, 8),
    "Bar": (2, 2),
    "Table 1": (7, 3),
    "Table 2": (12, 3),
    "Table 3": (17, 3),
    "Table 4": (21, 3),
    "Table 5": (7, 13),
    "Table 6": (12, 13),
    "Table 7": (17, 13),
    "Table 8": (21, 13),
}


class Ros2OptionalBridge:
    """Zero-cost optional bridge to ROS2 (/cmd_vel, /scan) if rclpy is installed on Raspberry Pi."""

    def __init__(self):
        self.available = False
        self._node = None
        self._cmd_pub = None
        try:
            import rclpy  # type: ignore
            from geometry_msgs.msg import Twist  # type: ignore

            if not rclpy.ok():
                rclpy.init()
            self._node = rclpy.create_node("robot_siri_autonomous_nav")
            self._cmd_pub = self._node.create_publisher(Twist, "/cmd_vel", 10)
            self._twist_cls = Twist
            self.available = True
        except Exception:
            self.available = False

    def publish_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        if not self.available or not self._cmd_pub:
            return
        try:
            msg = self._twist_cls()
            msg.linear.x = float(linear_x)
            msg.angular.z = float(angular_z)
            self._cmd_pub.publish(msg)
        except Exception:
            pass


class AutonomousNavigator:
    """Central Autonomous Navigation, Obstacle Avoidance & Mission Routing Engine."""

    def __init__(self, motor_cb: Callable[[str, int | None], dict]):
        self.motor_cb = motor_cb
        self.ros2 = Ros2OptionalBridge()
        self.lock = threading.Lock()

        # Custom-teachable station coordinates on 24x16 grid
        self.stations: dict[str, tuple[int, int]] = dict(STATION_COORDS)

        # Robot Pose on 24x16 grid
        self.pose_x = float(self.stations["Kitchen"][0])
        self.pose_y = float(self.stations["Kitchen"][1])
        self.heading_deg = 0.0  # 0 = +X (East/Hallway), 90 = +Y (South), -90 = -Y (North), 180 = -X (West/Kitchen)

        # Dynamic temporary obstacles {(gx, gy): expiry_unix_ts}
        self.dynamic_obstacles: dict[tuple[int, int], float] = {}

        # Live 3-zone proximity clearances (0.0 = blocked, 1.0 = completely clear)
        self.sensors = {
            "left_clear": 1.0,
            "center_clear": 1.0,
            "right_clear": 1.0,
            "center_cm": 200,
            "updated_ts": 0.0,
        }

        self.planned_path: list[tuple[int, int]] = []
        self.goal_name: str | None = None
        self.goal_xy: tuple[int, int] | None = None
        self.nav_status: str = "IDLE"  # IDLE, NAVIGATING, TAUGHT_REPLAY, AVOIDING_OBSTACLE, BLOCKED_WAITING, ARRIVED
        self.avoidance_events: int = 0
        self._nav_run_id: int = 0
        self._nav_thread: threading.Thread | None = None

    def _is_run_active(self, run_id: int) -> bool:
        with self.lock:
            return self._nav_run_id == run_id

    def set_station_coord(self, name: str, gx: int, gy: int) -> dict[str, tuple[int, int]]:
        gx = max(0, min(GRID_W - 1, int(gx)))
        gy = max(0, min(GRID_H - 1, int(gy)))
        with self.lock:
            self.stations[name] = (gx, gy)
            return dict(self.stations)

    def load_station_coords(self, mapping: dict) -> None:
        if not isinstance(mapping, dict):
            return
        with self.lock:
            for k, v in mapping.items():
                if isinstance(v, (list, tuple)) and len(v) == 2:
                    self.stations[str(k)] = (
                        max(0, min(GRID_W - 1, int(v[0]))),
                        max(0, min(GRID_H - 1, int(v[1]))),
                    )

    def _cleanup_expired_obstacles(self) -> None:
        now = time.time()
        expired = [k for k, exp in self.dynamic_obstacles.items() if exp <= now]
        for k in expired:
            self.dynamic_obstacles.pop(k, None)

    def add_dynamic_obstacle(self, gx: int, gy: int, ttl_sec: float = 25.0) -> None:
        gx = max(0, min(GRID_W - 1, int(gx)))
        gy = max(0, min(GRID_H - 1, int(gy)))
        if (gx, gy) in self.stations.values():
            ttl_sec = min(ttl_sec, 6.0)
        with self.lock:
            self.dynamic_obstacles[(gx, gy)] = time.time() + ttl_sec

    def clear_obstacles(self) -> None:
        with self.lock:
            self.dynamic_obstacles.clear()

    def update_sensor_zones(
        self,
        left_clear: float = 1.0,
        center_clear: float = 1.0,
        right_clear: float = 1.0,
        center_cm: int = 200,
    ) -> dict:
        with self.lock:
            self.sensors = {
                "left_clear": max(0.0, min(1.0, float(left_clear))),
                "center_clear": max(0.0, min(1.0, float(center_clear))),
                "right_clear": max(0.0, min(1.0, float(right_clear))),
                "center_cm": int(center_cm),
                "updated_ts": time.time(),
            }
        return dict(self.sensors)

    def compute_astar_path(
        self,
        start: tuple[int, int],
        goal: tuple[int, int],
    ) -> list[tuple[int, int]]:
        """8-connected A* shortest path avoiding dynamic obstacles on the 24x16 hotel grid."""
        self._cleanup_expired_obstacles()
        blocked = set(self.dynamic_obstacles.keys()) - {start, goal}

        def heuristic(a: tuple[int, int], b: tuple[int, int]) -> float:
            return math.hypot(b[0] - a[0], b[1] - a[1])

        open_heap: list[tuple[float, tuple[int, int]]] = [(0.0, start)]
        came_from: dict[tuple[int, int], tuple[int, int]] = {}
        g_score: dict[tuple[int, int], float] = {start: 0.0}

        neighbors = [
            (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
            (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414),
        ]

        while open_heap:
            _, current = heapq.heappop(open_heap)
            if current == goal:
                path = [current]
                while current in came_from:
                    current = came_from[current]
                    path.append(current)
                path.reverse()
                return path

            for dx, dy, cost in neighbors:
                nx, ny = current[0] + dx, current[1] + dy
                if not (0 <= nx < GRID_W and 0 <= ny < GRID_H):
                    continue
                if (nx, ny) in blocked:
                    continue
                tentative_g = g_score[current] + cost
                if tentative_g < g_score.get((nx, ny), 1e9):
                    came_from[(nx, ny)] = current
                    g_score[(nx, ny)] = tentative_g
                    f = tentative_g + heuristic((nx, ny), goal)
                    heapq.heappush(open_heap, (f, (nx, ny)))

        # Fallback direct line if completely boxed in
        return [start, goal]

    def stop_navigation(self) -> None:
        prev_thread = None
        with self.lock:
            self._nav_run_id += 1
            self.nav_status = "IDLE"
            self.planned_path = []
            prev_thread = self._nav_thread
            self._nav_thread = None
        self.motor_cb("stop", None)
        self.ros2.publish_cmd_vel(0.0, 0.0)
        if prev_thread is not None and prev_thread.is_alive() and prev_thread is not threading.current_thread():
            prev_thread.join(timeout=0.55)

    def navigate_to_station(
        self,
        station_name: str,
        on_arrived: Callable[[str], None] | None = None,
        on_blocked_voice: Callable[[str], None] | None = None,
        taught_steps: list[dict] | None = None,
    ) -> dict:
        """
        Autonomously drive to target station using either:
        - Taught Path Replay + 3-Zone Active Obstacle Pause/Resume Guard (when custom taught_steps exist), OR
        - 2D Grid A* Shortest-Path Planner with Active Obstacle Dodging.
        """
        self.stop_navigation()

        goal_xy = self.stations.get(station_name)
        if goal_xy is None:
            for k, v in self.stations.items():
                if k.lower() == station_name.lower():
                    station_name = k
                    goal_xy = v
                    break
        if goal_xy is None:
            goal_xy = (14, 8)

        start_xy = (int(round(self.pose_x)), int(round(self.pose_y)))
        path = self.compute_astar_path(start_xy, goal_xy)
        valid_taught = [
            s for s in (taught_steps or [])
            if isinstance(s, dict) and str(s.get("cmd", "")).lower() in ("forward", "backward", "left", "right", "stop")
        ]

        with self.lock:
            self._nav_run_id += 1
            my_run_id = self._nav_run_id
            self.goal_name = station_name
            self.goal_xy = goal_xy
            self.planned_path = path
            self.nav_status = "TAUGHT_REPLAY" if valid_taught else "NAVIGATING"

        def _taught_replay_loop():
            last_voice_warn = 0.0
            total_dur = max(0.2, sum(float(s.get("duration", 0.2)) for s in valid_taught))
            elapsed_total = 0.0
            sx, sy = float(start_xy[0]), float(start_xy[1])

            for step in valid_taught:
                if not self._is_run_active(my_run_id):
                    break
                cmd = str(step.get("cmd", "stop")).lower()
                rem = max(0.05, min(25.0, float(step.get("duration", 1.0))))
                spd = step.get("speed")

                if cmd == "stop":
                    self.motor_cb("stop", None)
                    self.ros2.publish_cmd_vel(0.0, 0.0)
                    time.sleep(min(rem, 0.5))
                    continue

                self.motor_cb(cmd, spd)
                while rem > 0 and self._is_run_active(my_run_id):
                    with self.lock:
                        sens = dict(self.sensors)
                    fresh = (time.time() - sens["updated_ts"]) < 4.0
                    center_blocked = fresh and cmd == "forward" and (sens["center_clear"] < 0.42 or sens["center_cm"] < 45)

                    if center_blocked:
                        self.motor_cb("stop", None)
                        self.ros2.publish_cmd_vel(0.0, 0.0)
                        with self.lock:
                            if self._nav_run_id == my_run_id:
                                self.nav_status = "BLOCKED_WAITING"
                                self.avoidance_events += 1
                        if on_blocked_voice and (time.time() - last_voice_warn) > 7.5:
                            last_voice_warn = time.time()
                            on_blocked_voice(station_name)
                        time.sleep(0.25)
                        if self._is_run_active(my_run_id):
                            self.motor_cb(cmd, spd)
                        continue

                    with self.lock:
                        if self._nav_run_id == my_run_id:
                            self.nav_status = "TAUGHT_REPLAY"
                    dt = min(0.08, rem)
                    time.sleep(dt)
                    if not self._is_run_active(my_run_id):
                        break
                    rem -= dt
                    elapsed_total += dt
                    frac = min(1.0, elapsed_total / total_dur)
                    idx = min(len(path) - 1, int(round(frac * (len(path) - 1))))
                    wp = path[idx]
                    with self.lock:
                        if self._nav_run_id == my_run_id:
                            self.pose_x = sx + (goal_xy[0] - sx) * frac if len(path) <= 2 else float(wp[0])
                            self.pose_y = sy + (goal_xy[1] - sy) * frac if len(path) <= 2 else float(wp[1])

            if self._is_run_active(my_run_id):
                self.motor_cb("stop", None)
                self.ros2.publish_cmd_vel(0.0, 0.0)
                with self.lock:
                    if self._nav_run_id == my_run_id:
                        self.pose_x, self.pose_y = float(goal_xy[0]), float(goal_xy[1])
                        self.nav_status = "ARRIVED"
                        self.planned_path = [goal_xy]
                if on_arrived:
                    on_arrived(station_name)

        def _drive_loop():
            last_voice_warn = 0.0
            while self._is_run_active(my_run_id):
                cur_xy = (int(round(self.pose_x)), int(round(self.pose_y)))
                if cur_xy == goal_xy:
                    self.motor_cb("stop", None)
                    self.ros2.publish_cmd_vel(0.0, 0.0)
                    with self.lock:
                        if self._nav_run_id == my_run_id:
                            self.pose_x, self.pose_y = float(goal_xy[0]), float(goal_xy[1])
                            self.nav_status = "ARRIVED"
                            self.planned_path = [goal_xy]
                    if on_arrived:
                        on_arrived(station_name)
                    return

                # Check live 3-zone obstacle sensors (fresh within last 4 seconds)
                with self.lock:
                    sens = dict(self.sensors)
                fresh = (time.time() - sens["updated_ts"]) < 4.0
                center_blocked = fresh and (sens["center_clear"] < 0.42 or sens["center_cm"] < 45)

                if center_blocked:
                    self.motor_cb("stop", None)
                    self.ros2.publish_cmd_vel(0.0, 0.0)
                    rad = math.radians(self.heading_deg)
                    obs_x = int(round(self.pose_x + math.cos(rad)))
                    obs_y = int(round(self.pose_y + math.sin(rad)))
                    self.add_dynamic_obstacle(obs_x, obs_y, ttl_sec=18.0)

                    left_ok = sens["left_clear"] >= 0.5
                    right_ok = sens["right_clear"] >= 0.5

                    if left_ok or right_ok:
                        with self.lock:
                            if self._nav_run_id == my_run_id:
                                self.nav_status = "AVOIDING_OBSTACLE"
                                self.avoidance_events += 1
                        dodge_dir = "left" if sens["left_clear"] >= sens["right_clear"] else "right"
                        self.motor_cb(dodge_dir, 175)
                        self.ros2.publish_cmd_vel(0.0, 0.6 if dodge_dir == "left" else -0.6)
                        time.sleep(0.45)
                        if not self._is_run_active(my_run_id):
                            return
                        self.motor_cb("forward", 165)
                        self.ros2.publish_cmd_vel(0.18, 0.0)
                        time.sleep(0.45)
                        if not self._is_run_active(my_run_id):
                            return
                        self.motor_cb("stop", None)
                        perp_angle = rad + (-math.pi / 2 if dodge_dir == "left" else math.pi / 2)
                        self.pose_x = max(0, min(GRID_W - 1, self.pose_x + math.cos(perp_angle) * 0.9))
                        self.pose_y = max(0, min(GRID_H - 1, self.pose_y + math.sin(perp_angle) * 0.9))
                        new_path = self.compute_astar_path((int(round(self.pose_x)), int(round(self.pose_y))), goal_xy)
                        with self.lock:
                            if self._nav_run_id == my_run_id:
                                self.planned_path = new_path
                        continue
                    else:
                        with self.lock:
                            if self._nav_run_id == my_run_id:
                                self.nav_status = "BLOCKED_WAITING"
                        if on_blocked_voice and (time.time() - last_voice_warn) > 8.0:
                            last_voice_warn = time.time()
                            on_blocked_voice(station_name)
                        time.sleep(0.5)
                        continue

                path_now = self.compute_astar_path(cur_xy, goal_xy)
                with self.lock:
                    if self._nav_run_id == my_run_id:
                        self.planned_path = path_now
                        self.nav_status = "NAVIGATING"

                next_wp = path_now[1] if len(path_now) > 1 else goal_xy
                dx = next_wp[0] - self.pose_x
                dy = next_wp[1] - self.pose_y
                desired_deg = math.degrees(math.atan2(dy, dx))
                angle_err = (desired_deg - self.heading_deg + 180) % 360 - 180

                if abs(angle_err) > 25:
                    turn_cmd = "right" if angle_err > 0 else "left"
                    self.motor_cb(turn_cmd, 170)
                    self.ros2.publish_cmd_vel(0.0, -0.5 if turn_cmd == "right" else 0.5)
                    time.sleep(0.22)
                    if not self._is_run_active(my_run_id):
                        return
                    self.heading_deg = desired_deg
                else:
                    self.heading_deg = desired_deg

                self.motor_cb("forward", None)
                self.ros2.publish_cmd_vel(0.25, 0.0)
                time.sleep(0.32)
                if not self._is_run_active(my_run_id):
                    return
                self.pose_x = float(next_wp[0])
                self.pose_y = float(next_wp[1])

        target_fn = _taught_replay_loop if valid_taught else _drive_loop
        t = threading.Thread(target=target_fn, daemon=True)
        with self.lock:
            self._nav_thread = t
        t.start()
        return {
            "ok": True,
            "goal": station_name,
            "mode": "TAUGHT_REPLAY" if valid_taught else "ASTAR_GRID",
            "waypoints": len(path),
            "taught_steps": len(valid_taught),
            "path": path,
        }

    def snapshot(self) -> dict:
        self._cleanup_expired_obstacles()
        with self.lock:
            return {
                "grid_w": GRID_W,
                "grid_h": GRID_H,
                "stations": dict(self.stations),
                "pose": {
                    "x": round(self.pose_x, 2),
                    "y": round(self.pose_y, 2),
                    "heading_deg": round(self.heading_deg, 1),
                },
                "goal_name": self.goal_name,
                "nav_status": self.nav_status,
                "planned_path": list(self.planned_path),
                "obstacles": [list(k) for k in self.dynamic_obstacles.keys()],
                "sensors": dict(self.sensors),
                "avoidance_events": self.avoidance_events,
                "ros2_bridge": self.ros2.available,
            }
