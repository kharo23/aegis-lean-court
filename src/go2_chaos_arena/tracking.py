"""Alpha-beta tracker: smoothed position and velocity from noisy position fixes."""

from __future__ import annotations

from dataclasses import dataclass

XY = tuple[float, float]


@dataclass
class AlphaBetaTracker:
    """Constant-velocity alpha-beta filter on a 2D point.

    alpha corrects position, beta corrects velocity; smaller values trust the model more
    (smoother, laggier). Velocity stays (0, 0) until the second fix.
    """

    alpha: float = 0.35
    beta: float = 0.06
    pos: XY | None = None
    vel: XY = (0.0, 0.0)
    t: float = 0.0

    def update(self, z: XY, now: float) -> tuple[XY, XY]:
        if self.pos is None:
            self.pos, self.t = z, now
            return self.pos, self.vel
        dt = now - self.t
        if dt <= 1e-6:
            return self.pos, self.vel
        px = self.pos[0] + self.vel[0] * dt
        py = self.pos[1] + self.vel[1] * dt
        rx, ry = z[0] - px, z[1] - py
        self.pos = (px + self.alpha * rx, py + self.alpha * ry)
        self.vel = (self.vel[0] + self.beta * rx / dt, self.vel[1] + self.beta * ry / dt)
        self.t = now
        return self.pos, self.vel
