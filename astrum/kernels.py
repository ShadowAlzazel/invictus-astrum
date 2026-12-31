"""The simulation's hot loops, compiled with Numba when it is installed."""
from __future__ import annotations

import math

import numpy as np

try:
    import numba
    HAVE_NUMBA = not numba.config.DISABLE_JIT
    WHY_NOT = "" if HAVE_NUMBA else "NUMBA_DISABLE_JIT is set"
    jit = numba.njit(cache=True, error_model="numpy", nogil=True)    # nogil: other threads run while a kernel does
except ImportError as e:                             # optional: the numpy paths stand in
    HAVE_NUMBA, WHY_NOT = False, f"{type(e).__name__}: {e}"

    def jit(f):
        return f


def status() -> str:
    """Whether the hot loops are compiled, in a line for the server's start and the benches."""
    if HAVE_NUMBA:
        return f"kernels compiled (Numba {numba.__version__})"
    fix = "" if "DISABLE_JIT" in WHY_NOT else ". Install Numba for this Python: python -m pip install numba"
    return f"kernels NOT compiled: they run as plain Python, some 100x slower ({WHY_NOT}){fix}"


@jit
def gravity(X, B, gm, oblate, oblate_k, oblate_E, use_j2):
    """Gravity (m/s²) at N points X (N×3) from M bodies at B (M×3) of GM gm, as fields.gravity."""
    N, M, K = X.shape[0], B.shape[0], oblate.shape[0]
    out = np.zeros((N, 3))
    for i in range(N):
        ax = ay = az = 0.0
        for j in range(M):
            dx, dy, dz = X[i, 0] - B[j, 0], X[i, 1] - B[j, 1], X[i, 2] - B[j, 2]
            r2 = dx * dx + dy * dy + dz * dz
            if r2 == 0.0:
                continue
            f = gm[j] / (r2 * math.sqrt(r2))
            ax -= f * dx
            ay -= f * dy
            az -= f * dz
        if use_j2:
            for k in range(K):
                j = oblate[k]
                dx, dy, dz = X[i, 0] - B[j, 0], X[i, 1] - B[j, 1], X[i, 2] - B[j, 2]
                r2 = dx * dx + dy * dy + dz * dz
                if r2 == 0.0:
                    continue
                E = oblate_E[k]
                l0 = dx * E[0, 0] + dy * E[1, 0] + dz * E[2, 0]
                l1 = dx * E[0, 1] + dy * E[1, 1] + dz * E[2, 1]
                l2 = dx * E[0, 2] + dy * E[1, 2] + dz * E[2, 2]
                f = oblate_k[k] / (r2 * r2 * math.sqrt(r2))
                q = 5.0 * l2 * l2 / r2
                g0, g1, g2 = -f * l0 * (1.0 - q), -f * l1 * (1.0 - q), -f * l2 * (3.0 - q)
                ax += E[0, 0] * g0 + E[0, 1] * g1 + E[0, 2] * g2
                ay += E[1, 0] * g0 + E[1, 1] * g1 + E[1, 2] * g2
                az += E[2, 0] * g0 + E[2, 1] * g1 + E[2, 2] * g2
        out[i, 0], out[i, 1], out[i, 2] = ax, ay, az
    return out


@jit
def gravity_times(X, B, gm, oblate, oblate_k, oblate_E, use_j2):
    """gravity at T moments at once."""
    out = np.empty_like(X)
    for t in range(X.shape[0]):
        out[t] = gravity(X[t], B[t], gm, oblate, oblate_k, oblate_E, use_j2)
    return out


@jit
def eta_1d(d, closing, lateral, a):
    """sim.eta_s: time to stop at a point d away, bang-bang along the line."""
    if a <= 0.0:
        return d / closing if closing > 0.0 else math.inf
    if closing >= 0.0:
        stop = closing * closing / (2.0 * a)
        if stop <= d:
            t = (2.0 * math.sqrt(a * d + closing * closing / 2.0) - closing) / a
        else:
            t = closing / a + 2.0 * math.sqrt((stop - d) / a)
    else:
        w = -closing
        t = w / a + 2.0 * math.sqrt((d + w * w / (2.0 * a)) / a)
    return t + lateral / a


@jit
def _guide(ux, uy, uz, d, qx, qy, qz, fx, fy, fz, pull, a, brake, div):
    ab = max(brake * a - pull, 0.1 * brake * a)
    want = math.sqrt(2.0 * ab * d)
    cx, cy, cz = (ux * want - qx) / div - fx, (uy * want - qy) / div - fy, (uz * want - qz) / div - fz
    n = math.sqrt(cx * cx + cy * cy + cz * cz)
    if n > a:
        f = a / n
        cx, cy, cz, n = cx * f, cy * f, cz * f, a
    return cx, cy, cz, n


@jit
def _surface(x, w, B, rad, t, node_t0, node_h, NP, NV):
    for j in range(B.shape[0]):
        if rad[j] <= 0.0:
            continue
        dx, dy, dz = x[0] - B[j, 0], x[1] - B[j, 1], x[2] - B[j, 2]
        r2 = dx * dx + dy * dy + dz * dz
        if r2 >= rad[j] * rad[j]:
            continue
        n = math.sqrt(r2)
        if n > 0.0:
            ux, uy, uz = dx / n, dy / n, dz / n
        else:
            ux, uy, uz = 0.0, 0.0, 1.0
        x[0], x[1], x[2] = B[j, 0] + ux * rad[j], B[j, 1] + uy * rad[j], B[j, 2] + uz * rad[j]
        y = (t - node_t0) / node_h
        k = min(max(int(math.floor(y)), 0), NP.shape[0] - 2)
        u = y - k
        p0, p1 = (6 * u * u - 6 * u) / node_h, (6 * u - 6 * u * u) / node_h
        v0, v1 = 3 * u * u - 4 * u + 1, 3 * u * u - 2 * u
        into = 0.0
        for c, e in ((0, ux), (1, uy), (2, uz)):
            Vb = p0 * NP[k, j, c] + p1 * NP[k + 1, j, c] + v0 * NV[k, j, c] + v1 * NV[k + 1, j, c]
            into += (w[c] - Vb) * e
        if into < 0.0:
            w[0], w[1], w[2] = w[0] - into * ux, w[1] - into * uy, w[2] - into * uz


@jit
def predict(r, v, a, t0, t_from, R0, V0, moving, knots, knot_t0, knot_dt, standoff, node_t0, node_h, NP, NV, gm, rad,
            brake, arrive_m, arrive_ms, step_share, step_min, step_max, horizon, max_steps, state):
    """sim.Fleet._predict, compiled."""
    x = np.array([r[0], r[1], r[2]])
    w = np.array([v[0], v[1], v[2]])
    t = t_from
    M = gm.shape[0]
    B = np.empty((M, 3))
    for step in range(max_steps):
        state[0], state[1], state[2], state[3], state[4], state[5] = x[0], x[1], x[2], w[0], w[1], w[2]
        state[6], state[7], state[8] = t, step, 0.0
        rx, ry, rz = x[0], x[1], x[2]
        vx, vy, vz = w[0], w[1], w[2]
        el = t - t0
        Ax = Ay = Az = 0.0
        if moving:
            Rx, Ry, Rz = R0[0] + V0[0] * el, R0[1] + V0[1] * el, R0[2] + V0[2] * el
            Vx, Vy, Vz = V0[0], V0[1], V0[2]
        else:
            y = (t - knot_t0) / knot_dt
            k = int(y)
            if k + 1 >= knots.shape[0]:
                state[8] = 1.0
                return math.inf
            u = y - k
            Vx = (knots[k + 1, 0] - knots[k, 0]) / knot_dt
            Vy = (knots[k + 1, 1] - knots[k, 1]) / knot_dt
            Vz = (knots[k + 1, 2] - knots[k, 2]) / knot_dt
            Rx, Ry, Rz = knots[k, 0] + Vx * knot_dt * u, knots[k, 1] + Vy * knot_dt * u, knots[k, 2] + Vz * knot_dt * u
            if k >= 1:
                Ax = (knots[k + 1, 0] - 2 * knots[k, 0] + knots[k - 1, 0]) / (knot_dt * knot_dt)
                Ay = (knots[k + 1, 1] - 2 * knots[k, 1] + knots[k - 1, 1]) / (knot_dt * knot_dt)
                Az = (knots[k + 1, 2] - 2 * knots[k, 2] + knots[k - 1, 2]) / (knot_dt * knot_dt)
        dx, dy, dz = Rx - rx, Ry - ry, Rz - rz
        if standoff > 0.0:
            n = math.sqrt(dx * dx + dy * dy + dz * dz)
            if n > 1.0:
                s = min(standoff, n) / n
                dx, dy, dz = dx - dx * s, dy - dy * s, dz - dz * s
        d = math.sqrt(dx * dx + dy * dy + dz * dz)
        qx, qy, qz = vx - Vx, vy - Vy, vz - Vz
        if d < arrive_m and qx * qx + qy * qy + qz * qz < arrive_ms * arrive_ms:
            return t
        if el > horizon:
            return math.inf
        if d > 0.0:
            ux, uy, uz = dx / d, dy / d, dz / d
        else:
            ux = uy = uz = 0.0
        closing = qx * ux + qy * uy + qz * uz
        lx, ly, lz = qx - closing * ux, qy - closing * uy, qz - closing * uz
        dt = min(max(step_share * eta_1d(d, closing, math.sqrt(lx * lx + ly * ly + lz * lz), a), step_min), step_max)
        # bodies at t, from the table's nodes; gravity where she is, and at the stop point
        y = (t - node_t0) / node_h
        k = int(math.floor(y))
        if k < 0 or k + 1 >= NP.shape[0]:
            state[8] = 1.0
            return math.inf
        u = y - k
        u2, u3 = u * u, u * u * u
        h00, h10, h01, h11 = 2 * u3 - 3 * u2 + 1, (u3 - 2 * u2 + u) * node_h, 3 * u2 - 2 * u3, (u3 - u2) * node_h
        for j in range(M):
            for c in range(3):
                B[j, c] = h00 * NP[k, j, c] + h10 * NV[k, j, c] + h01 * NP[k + 1, j, c] + h11 * NV[k + 1, j, c]
        gx = gy = gz = 0.0
        px, py, pz = Ax, Ay, Az
        for j in range(M):
            ex, ey, ez = rx - B[j, 0], ry - B[j, 1], rz - B[j, 2]
            r2 = ex * ex + ey * ey + ez * ez
            if r2 > 0.0:
                f = gm[j] / (r2 * math.sqrt(r2))
                gx, gy, gz = gx - f * ex, gy - f * ey, gz - f * ez
            ex, ey, ez = rx + dx - B[j, 0], ry + dy - B[j, 1], rz + dz - B[j, 2]
            r2 = ex * ex + ey * ey + ez * ez
            if r2 > 0.0:
                f = gm[j] / (r2 * math.sqrt(r2))
                px, py, pz = px + f * ex, py + f * ey, pz + f * ez
        cx, cy, cz, _ = _guide(ux, uy, uz, d, qx, qy, qz, gx - Ax, gy - Ay, gz - Az,
                               math.sqrt(px * px + py * py + pz * pz), a, brake, max(2.0 * dt, 4.0))
        w[0] += (gx + cx) * dt
        w[1] += (gy + cy) * dt
        w[2] += (gz + cz) * dt
        x[0] += w[0] * dt
        x[1] += w[1] * dt
        x[2] += w[2] * dt
        _surface(x, w, B, rad, t, node_t0, node_h, NP, NV)
        t += dt
    state[7] = max_steps
    return math.inf


@jit
def _interp1(x, xp, fp):
    n = xp.shape[0]
    if x <= xp[0]:
        return fp[0]
    if x >= xp[n - 1]:
        return fp[n - 1]
    lo = 0
    hi = n - 1
    while hi - lo > 1:
        mid = (lo + hi) >> 1
        if xp[mid] <= x:
            lo = mid
        else:
            hi = mid
    return fp[lo] + (fp[hi] - fp[lo]) * (x - xp[lo]) / (xp[hi] - xp[lo])


@jit
def _share_from(deg, aspect_deg, aspect_share):
    best = _interp1(deg, aspect_deg, aspect_share)
    for x in range(aspect_deg.shape[0]):
        if aspect_deg[x] >= deg and aspect_share[x] > best:
            best = aspect_share[x]
    return best


@jit
def _axes(m, o, km, V, DIR, PING, s_start, body, every, at, active, wax, due):
    fx, fy, fz = DIR[m, o, 0], DIR[m, o, 1], DIR[m, o, 2]
    if fx * fx + fy * fy + fz * fz <= 0.25:
        fx, fy, fz = V[m, o, 0], V[m, o, 1], V[m, o, 2]
    fn = math.sqrt(fx * fx + fy * fy + fz * fz)
    if fn > 1e-9:
        fx, fy, fz = fx / fn, fy / fn, fz / fn
    else:
        fx, fy, fz = 1.0, 0.0, 0.0
    if abs(fz) > 0.99:
        sx, sy, sz = fz, 0.0, -fx
    else:
        sx, sy, sz = -fy, fx, 0.0
    sn = math.sqrt(sx * sx + sy * sy + sz * sz)
    sx, sy, sz = sx / sn, sy / sn, sz / sn
    ux2, uy2, uz2 = fy * sz - fz * sy, fz * sx - fx * sz, fx * sy - fy * sx
    for s in range(s_start[o], s_start[o + 1]):
        due[s] = (km[m] - at[s]) % every[s] == 0 and (PING[m, o] or not active[s])
        if due[s]:
            wax[s, 0] = body[s, 0] * fx + body[s, 1] * sx + body[s, 2] * ux2
            wax[s, 1] = body[s, 0] * fy + body[s, 1] * sy + body[s, 2] * uy2
            wax[s, 2] = body[s, 0] * fz + body[s, 1] * sz + body[s, 2] * uz2


@jit
def sweep(km, R, V, DIR, THRUST, COLD, HEAT, PING, ve, quiet, emit, aspect_deg, aspect_share, cold_share, recover,
          cl_start, cl_rows, br_start, s_start, body, cosr, thr, every, at, active, reach, tgt, tb_start, thr_min,
          act_reach, classify, identify, bound, best_s, best_f, best_d, best_p, best_act, best_cls, best_ident):
    """astrum/detect.py's sweep, compiled."""
    T, C, S, Q = km.shape[0], cl_start.shape[0] - 1, cosr.shape[0], tgt.shape[0]
    N_obs = R.shape[1]
    for m in range(T):
        for q in range(Q):
            best_s[m, q], best_f[m, q], best_act[m, q], best_cls[m, q], best_ident[m, q] = -1, -1.0, False, False, False
    share_max = 0.0
    for x in range(aspect_share.shape[0]):
        share_max = max(share_max, aspect_share[x])
    cc, crad, cthr, creach = np.empty((C, 3)), np.empty(C), np.empty(C), np.empty(C)
    B = br_start.shape[0] - 1
    bc, brad, bthr, breach = np.empty((B, 3)), np.empty(B), np.empty(B), np.empty(B)
    TB = tb_start.shape[0] - 1
    hit_b = np.empty(B, dtype=np.int64)
    t_jet, t_base, t_pmax = np.empty(Q), np.empty(Q), np.empty(Q)
    due_thr, due_act = np.empty(N_obs), np.empty(N_obs)
    axes_at = np.full(N_obs, -1, dtype=np.int64)
    wax, due = np.zeros((S, 3)), np.zeros(S, dtype=np.bool_)
    near, key, gaps, sb = np.empty(C, dtype=np.int64), np.empty(C), np.empty(C), np.empty(C)
    # F8: adaptive 3D cell grid over active observer groups for O(N) large-fleet sweeps
    MAX_CELLS = 1024
    cell_cnt = np.empty(MAX_CELLS, dtype=np.int64)
    cell_start = np.empty(MAX_CELLS + 1, dtype=np.int64)
    cell_cur = np.empty(MAX_CELLS, dtype=np.int64)
    cell_grp = np.empty(max(C, 1), dtype=np.int64)
    grp_cell = np.empty(max(C, 1), dtype=np.int64)
    cell_rad = np.empty(MAX_CELLS)
    cell_thr = np.empty(MAX_CELLS)
    cell_reach = np.empty(MAX_CELLS)
    four_pi = 4.0 * math.pi
    inv_four_pi = 1.0 / four_pi
    rad2deg = 180.0 / math.pi
    k = 0
    for m in range(T):
        kmm = km[m]
        for c in range(C):
            sx = sy = sz = 0.0
            nn = 0
            for q in range(cl_start[c], cl_start[c + 1]):
                o = cl_rows[q]
                if R[m, o, 0] != R[m, o, 0]:
                    due_thr[o] = np.inf
                    due_act[o] = 0.0
                    continue
                if bound:
                    tmin_o = np.inf
                    ra_o = 0.0
                    po = PING[m, o]
                    for s in range(s_start[o], s_start[o + 1]):
                        if (kmm - at[s]) % every[s] == 0:
                            if active[s]:
                                if po and reach[s] > ra_o:
                                    ra_o = reach[s]
                            elif thr[s] < tmin_o:
                                tmin_o = thr[s]
                    due_thr[o] = tmin_o
                    due_act[o] = ra_o
                    if tmin_o == np.inf and ra_o <= 0.0:
                        continue
                else:
                    due_thr[o] = thr_min[o]
                    due_act[o] = act_reach[o] if PING[m, o] else 0.0
                sx += R[m, o, 0]
                sy += R[m, o, 1]
                sz += R[m, o, 2]
                nn += 1
            crad[c] = -1.0
            if nn == 0:
                continue
            ccx, ccy, ccz = sx / nn, sy / nn, sz / nn
            cc[c, 0], cc[c, 1], cc[c, 2] = ccx, ccy, ccz
            rad2, tmin, ra = 0.0, np.inf, 0.0
            for q in range(cl_start[c], cl_start[c + 1]):
                o = cl_rows[q]
                if due_thr[o] == np.inf and due_act[o] <= 0.0:
                    continue
                dx, dy, dz = R[m, o, 0] - ccx, R[m, o, 1] - ccy, R[m, o, 2] - ccz
                d2 = dx * dx + dy * dy + dz * dz
                if d2 > rad2:
                    rad2 = d2
                if due_thr[o] < tmin:
                    tmin = due_thr[o]
                if due_act[o] > ra:
                    ra = due_act[o]
            crad[c], cthr[c], creach[c] = math.sqrt(rad2), tmin, ra
        for b in range(B):
            sx = sy = sz = 0.0
            nn = 0
            for c in range(br_start[b], br_start[b + 1]):
                if crad[c] >= 0.0:
                    sx += cc[c, 0]
                    sy += cc[c, 1]
                    sz += cc[c, 2]
                    nn += 1
            brad[b] = -1.0
            if nn == 0:
                continue
            bcx, bcy, bcz = sx / nn, sy / nn, sz / nn
            bc[b, 0], bc[b, 1], bc[b, 2] = bcx, bcy, bcz
            rad, tmin, ra = 0.0, np.inf, 0.0
            for c in range(br_start[b], br_start[b + 1]):
                if crad[c] < 0.0:
                    continue
                dx, dy, dz = cc[c, 0] - bcx, cc[c, 1] - bcy, cc[c, 2] - bcz
                r_c = math.sqrt(dx * dx + dy * dy + dz * dz) + crad[c]
                if r_c > rad:
                    rad = r_c
                if cthr[c] < tmin:
                    tmin = cthr[c]
                if creach[c] > ra:
                    ra = creach[c]
            brad[b], bthr[b], breach[b] = rad, tmin, ra
        # Build F8 spatial grid over active observer groups when enough groups exist
        n_act = 0
        xmin = ymin = zmin = np.inf
        xmax = ymax = zmax = -np.inf
        max_crad = 0.0
        min_cthr = np.inf
        max_creach = 0.0
        for c in range(C):
            if crad[c] < 0.0:
                continue
            n_act += 1
            cx_, cy_, cz_ = cc[c, 0], cc[c, 1], cc[c, 2]
            if cx_ < xmin: xmin = cx_
            if cx_ > xmax: xmax = cx_
            if cy_ < ymin: ymin = cy_
            if cy_ > ymax: ymax = cy_
            if cz_ < zmin: zmin = cz_
            if cz_ > zmax: zmax = cz_
            if crad[c] > max_crad: max_crad = crad[c]
            if cthr[c] < min_cthr: min_cthr = cthr[c]
            if creach[c] > max_creach: max_creach = creach[c]
        use_grid = bound and n_act >= 32
        GX = GY = GZ = ncells = 1
        inv_dx = inv_dy = inv_dz = 0.0
        cell_dx = cell_dy = cell_dz = 1.0
        if use_grid:
            sx = max(xmax - xmin, 1.0)
            sy = max(ymax - ymin, 1.0)
            sz = max(zmax - zmin, 1.0)
            if sz < 0.25 * max(sx, sy):
                GX, GY, GZ = 16, 16, 4
            else:
                GX, GY, GZ = 8, 8, 8
            ncells = GX * GY * GZ
            inv_dx, inv_dy, inv_dz = GX / sx, GY / sy, GZ / sz
            cell_dx, cell_dy, cell_dz = sx / GX, sy / GY, sz / GZ
            for cid in range(ncells):
                cell_cnt[cid] = 0
                cell_rad[cid] = -1.0
                cell_thr[cid] = np.inf
                cell_reach[cid] = 0.0
            for c in range(C):
                if crad[c] < 0.0:
                    continue
                ix = int((cc[c, 0] - xmin) * inv_dx)
                if ix < 0: ix = 0
                elif ix >= GX: ix = GX - 1
                iy = int((cc[c, 1] - ymin) * inv_dy)
                if iy < 0: iy = 0
                elif iy >= GY: iy = GY - 1
                iz = int((cc[c, 2] - zmin) * inv_dz)
                if iz < 0: iz = 0
                elif iz >= GZ: iz = GZ - 1
                cid = (ix * GY + iy) * GZ + iz
                grp_cell[c] = cid
                cell_cnt[cid] += 1
                if crad[c] > cell_rad[cid]: cell_rad[cid] = crad[c]
                if cthr[c] < cell_thr[cid]: cell_thr[cid] = cthr[c]
                if creach[c] > cell_reach[cid]: cell_reach[cid] = creach[c]
            acc_c = 0
            for cid in range(ncells):
                cell_start[cid] = acc_c
                cell_cur[cid] = acc_c
                acc_c += cell_cnt[cid]
            cell_start[ncells] = acc_c
            for c in range(C):
                if crad[c] < 0.0:
                    continue
                cid = grp_cell[c]
                cell_grp[cell_cur[cid]] = c
                cell_cur[cid] += 1
        for tb in range(TB):
            q0, q1 = tb_start[tb], tb_start[tb + 1]
            tsx = tsy = tsz = 0.0
            tnn = 0
            tpmax = 0.0
            for q in range(q0, q1):
                j = tgt[q]
                if R[m, j, 0] != R[m, j, 0]:
                    t_pmax[q] = -1.0
                    continue
                if COLD[m, j] > 0.5:
                    rads = cold_share * quiet[j]
                else:
                    rads = quiet[j] * (1.0 + (recover if HEAT[m, j] > 0.0 else 0.0))
                jet = 0.5 * THRUST[m, j] * ve[j] if THRUST[m, j] > 0.0 else 0.0
                base = rads + (emit[j] if PING[m, j] else 0.0)
                pm = base + jet * share_max
                t_jet[q], t_base[q], t_pmax[q] = jet, base, pm
                if pm > tpmax:
                    tpmax = pm
                tsx += R[m, j, 0]
                tsy += R[m, j, 1]
                tsz += R[m, j, 2]
                tnn += 1
            if tnn == 0:
                continue
            tcx, tcy, tcz = tsx / tnn, tsy / tnn, tsz / tnn
            trad2 = 0.0
            for q in range(q0, q1):
                if t_pmax[q] < 0.0:
                    continue
                j = tgt[q]
                dx, dy, dz = R[m, j, 0] - tcx, R[m, j, 1] - tcy, R[m, j, 2] - tcz
                d2 = dx * dx + dy * dy + dz * dz
                if d2 > trad2:
                    trad2 = d2
            trad = math.sqrt(trad2)
            nb_hit = -1
            if use_grid:
                tb_lim = max_creach
                if min_cthr < np.inf:
                    plim = math.sqrt(tpmax * inv_four_pi / min_cthr)
                    if plim > tb_lim:
                        tb_lim = plim
                tb_pad = trad + tb_lim * (1.0 + 1e-9) + max_crad + 1.0
                if (tcx + tb_pad < xmin or tcx - tb_pad > xmax
                        or tcy + tb_pad < ymin or tcy - tb_pad > ymax
                        or tcz + tb_pad < zmin or tcz - tb_pad > zmax):
                    continue
                tix0 = int(math.floor((tcx - tb_pad - xmin) * inv_dx))
                tix1 = int(math.floor((tcx + tb_pad - xmin) * inv_dx))
                tiy0 = int(math.floor((tcy - tb_pad - ymin) * inv_dy))
                tiy1 = int(math.floor((tcy + tb_pad - ymin) * inv_dy))
                tiz0 = int(math.floor((tcz - tb_pad - zmin) * inv_dz))
                tiz1 = int(math.floor((tcz + tb_pad - zmin) * inv_dz))
                if tix0 < 0: tix0 = 0
                if tix1 >= GX: tix1 = GX - 1
                if tiy0 < 0: tiy0 = 0
                if tiy1 >= GY: tiy1 = GY - 1
                if tiz0 < 0: tiz0 = 0
                if tiz1 >= GZ: tiz1 = GZ - 1
                tb_cells = (tix1 - tix0 + 1) * (tiy1 - tiy0 + 1) * (tiz1 - tiz0 + 1)
                if tb_cells <= B:
                    any_cell = False
                    for ix in range(tix0, tix1 + 1):
                        cx0 = xmin + ix * cell_dx
                        cx1 = cx0 + cell_dx
                        ddx = cx0 - tcx if tcx < cx0 else (tcx - cx1 if tcx > cx1 else 0.0)
                        for iy in range(tiy0, tiy1 + 1):
                            cy0 = ymin + iy * cell_dy
                            cy1 = cy0 + cell_dy
                            ddy = cy0 - tcy if tcy < cy0 else (tcy - cy1 if tcy > cy1 else 0.0)
                            base_c = (ix * GY + iy) * GZ
                            for iz in range(tiz0, tiz1 + 1):
                                cid = base_c + iz
                                if cell_start[cid] == cell_start[cid + 1]:
                                    continue
                                cz0 = zmin + iz * cell_dz
                                cz1 = cz0 + cell_dz
                                ddz = cz0 - tcz if tcz < cz0 else (tcz - cz1 if tcz > cz1 else 0.0)
                                clim = cell_reach[cid]
                                if cell_thr[cid] < np.inf:
                                    plim = math.sqrt(tpmax * inv_four_pi / cell_thr[cid])
                                    if plim > clim:
                                        clim = plim
                                callow = trad + cell_rad[cid] + clim * (1.0 + 1e-9) + 1.0
                                if ddx * ddx + ddy * ddy + ddz * ddz <= callow * callow:
                                    any_cell = True
                                    break
                            if any_cell:
                                break
                        if any_cell:
                            break
                    if not any_cell:
                        continue
            else:
                nb_hit = 0
                for b in range(B):
                    if brad[b] < 0.0:
                        continue
                    dx, dy, dz = tcx - bc[b, 0], tcy - bc[b, 1], tcz - bc[b, 2]
                    lim = breach[b]
                    if bthr[b] < np.inf:
                        plim = math.sqrt(tpmax * inv_four_pi / bthr[b])
                        if plim > lim:
                            lim = plim
                    allow = brad[b] + trad + lim * (1.0 + 1e-9) + 1.0
                    if dx * dx + dy * dy + dz * dz <= allow * allow:
                        hit_b[nb_hit] = b
                        nb_hit += 1
                if nb_hit == 0:
                    continue
            for q in range(q0, q1):
                pmax = t_pmax[q]
                if pmax < 0.0:
                    continue
                j = tgt[q]
                rx, ry, rz = R[m, j, 0], R[m, j, 1], R[m, j, 2]
                jet, base = t_jet[q], t_base[q]
                nc = 0
                did_grid = False
                if use_grid:
                    g_lim = max_creach
                    if min_cthr < np.inf:
                        plim = math.sqrt(pmax * inv_four_pi / min_cthr)
                        if plim > g_lim:
                            g_lim = plim
                    pad = g_lim * (1.0 + 1e-9) + max_crad + 1.0
                    if (rx + pad < xmin or rx - pad > xmax
                            or ry + pad < ymin or ry - pad > ymax
                            or rz + pad < zmin or rz - pad > zmax):
                        continue
                    ix0 = int(math.floor((rx - pad - xmin) * inv_dx))
                    ix1 = int(math.floor((rx + pad - xmin) * inv_dx))
                    iy0 = int(math.floor((ry - pad - ymin) * inv_dy))
                    iy1 = int(math.floor((ry + pad - ymin) * inv_dy))
                    iz0 = int(math.floor((rz - pad - zmin) * inv_dz))
                    iz1 = int(math.floor((rz + pad - zmin) * inv_dz))
                    if ix0 < 0: ix0 = 0
                    if ix1 >= GX: ix1 = GX - 1
                    if iy0 < 0: iy0 = 0
                    if iy1 >= GY: iy1 = GY - 1
                    if iz0 < 0: iz0 = 0
                    if iz1 >= GZ: iz1 = GZ - 1
                    box_cells = (ix1 - ix0 + 1) * (iy1 - iy0 + 1) * (iz1 - iz0 + 1)
                    if box_cells <= n_act and box_cells < (ncells >> 1):
                        did_grid = True
                        for ix in range(ix0, ix1 + 1):
                            cx0 = xmin + ix * cell_dx
                            cx1 = cx0 + cell_dx
                            ddx = cx0 - rx if rx < cx0 else (rx - cx1 if rx > cx1 else 0.0)
                            for iy in range(iy0, iy1 + 1):
                                cy0 = ymin + iy * cell_dy
                                cy1 = cy0 + cell_dy
                                ddy = cy0 - ry if ry < cy0 else (ry - cy1 if ry > cy1 else 0.0)
                                base_c = (ix * GY + iy) * GZ
                                for iz in range(iz0, iz1 + 1):
                                    cid = base_c + iz
                                    s0, s1 = cell_start[cid], cell_start[cid + 1]
                                    if s0 == s1:
                                        continue
                                    cz0 = zmin + iz * cell_dz
                                    cz1 = cz0 + cell_dz
                                    ddz = cz0 - rz if rz < cz0 else (rz - cz1 if rz > cz1 else 0.0)
                                    clim = cell_reach[cid]
                                    if cell_thr[cid] < np.inf:
                                        plim = math.sqrt(pmax * inv_four_pi / cell_thr[cid])
                                        if plim > clim:
                                            clim = plim
                                    callow = cell_rad[cid] + clim * (1.0 + 1e-9) + 1.0
                                    if ddx * ddx + ddy * ddy + ddz * ddz > callow * callow:
                                        continue
                                    for gp in range(s0, s1):
                                        c = cell_grp[gp]
                                        dx, dy, dz = rx - cc[c, 0], ry - cc[c, 1], rz - cc[c, 2]
                                        lim = creach[c]
                                        if cthr[c] < np.inf:
                                            plim = math.sqrt(pmax * inv_four_pi / cthr[c])
                                            if plim > lim:
                                                lim = plim
                                        allow = crad[c] + lim
                                        d2 = dx * dx + dy * dy + dz * dz
                                        if d2 > allow * allow:
                                            continue
                                        D = math.sqrt(d2)
                                        g = D - crad[c]
                                        share = share_max
                                        if g > 0.0 and jet > 0.0:
                                            cs = min(max((dx * DIR[m, j, 0] + dy * DIR[m, j, 1] + dz * DIR[m, j, 2]) / D, -1.0), 1.0)
                                            share = _share_from(max((math.acos(cs) - math.asin(min(crad[c] / D, 1.0))) * rad2deg, 0.0),
                                                                aspect_deg, aspect_share)
                                        x = nc
                                        kk = (base + jet * share) * inv_four_pi / (g * g) if g > 0.0 else np.inf
                                        while x > 0 and key[x - 1] < kk:
                                            near[x], key[x], gaps[x], sb[x] = near[x - 1], key[x - 1], gaps[x - 1], sb[x - 1]
                                            x -= 1
                                        near[x], key[x], gaps[x], sb[x] = c, kk, g, share
                                        nc += 1
                if not did_grid:
                    if nb_hit < 0:
                        nb_hit = 0
                        for b in range(B):
                            if brad[b] < 0.0:
                                continue
                            dx, dy, dz = tcx - bc[b, 0], tcy - bc[b, 1], tcz - bc[b, 2]
                            lim = breach[b]
                            if bthr[b] < np.inf:
                                plim = math.sqrt(tpmax * inv_four_pi / bthr[b])
                                if plim > lim:
                                    lim = plim
                            allow = brad[b] + trad + lim * (1.0 + 1e-9) + 1.0
                            if dx * dx + dy * dy + dz * dz <= allow * allow:
                                hit_b[nb_hit] = b
                                nb_hit += 1
                        if nb_hit == 0:
                            break
                    for ib in range(nb_hit):
                        b = hit_b[ib]
                        dx, dy, dz = rx - bc[b, 0], ry - bc[b, 1], rz - bc[b, 2]
                        lim = breach[b]
                        if bthr[b] < np.inf:
                            plim = math.sqrt(pmax * inv_four_pi / bthr[b])
                            if plim > lim:
                                lim = plim
                        allow = brad[b] + lim * (1.0 + 1e-9) + 1.0
                        if dx * dx + dy * dy + dz * dz > allow * allow:
                            continue
                        for c in range(br_start[b], br_start[b + 1]):
                            if crad[c] < 0.0:
                                continue
                            dx, dy, dz = rx - cc[c, 0], ry - cc[c, 1], rz - cc[c, 2]
                            lim = creach[c]
                            if cthr[c] < np.inf:
                                plim = math.sqrt(pmax * inv_four_pi / cthr[c])
                                if plim > lim:
                                    lim = plim
                            allow = crad[c] + lim
                            d2 = dx * dx + dy * dy + dz * dz
                            if d2 > allow * allow:
                                continue
                            D = math.sqrt(d2)
                            g = D - crad[c]
                            share = share_max
                            if bound and g > 0.0 and jet > 0.0:
                                cs = min(max((dx * DIR[m, j, 0] + dy * DIR[m, j, 1] + dz * DIR[m, j, 2]) / D, -1.0), 1.0)
                                share = _share_from(max((math.acos(cs) - math.asin(min(crad[c] / D, 1.0))) * rad2deg, 0.0),
                                                    aspect_deg, aspect_share)
                            x = nc
                            kk = (base + jet * share) * inv_four_pi / (g * g) if g > 0.0 else np.inf
                            while bound and x > 0 and key[x - 1] < kk:
                                near[x], key[x], gaps[x], sb[x] = near[x - 1], key[x - 1], gaps[x - 1], sb[x - 1]
                                x -= 1
                            near[x], key[x], gaps[x], sb[x] = c, kk, g, share
                            nc += 1
                for x in range(nc):
                    c, g = near[x], gaps[x]
                    if bound and best_f[m, q] >= 0.0 and key[x] <= best_f[m, q] and g > 0.0:
                        ig2 = inv_four_pi / (g * g)
                        if (best_cls[m, q] or (jet * sb[x] * ig2 < classify * cthr[c] and creach[c] < g)) \
                                and (best_ident[m, q] or base * ig2 < identify * cthr[c]):
                            continue
                    for qq in range(cl_start[c], cl_start[c + 1]):
                        o = cl_rows[qq]
                        to = due_thr[o]
                        ao = due_act[o]
                        if to == np.inf and ao <= 0.0:
                            continue
                        dx, dy, dz = rx - R[m, o, 0], ry - R[m, o, 1], rz - R[m, o, 2]
                        d2 = dx * dx + dy * dy + dz * dz
                        if d2 <= 0.0:
                            continue
                        lim = ao
                        if to < np.inf:
                            plim = math.sqrt(pmax * inv_four_pi / to)
                            if plim > lim:
                                lim = plim
                        if d2 > lim * lim:
                            continue
                        d = math.sqrt(d2)
                        inv_d = 1.0 / d
                        ux, uy, uz = dx * inv_d, dy * inv_d, dz * inv_d
                        plume = 0.0
                        if jet > 0.0:                   # toward her: (-u); off her tail (-dir): cos = u . dir
                            cs = min(max(ux * DIR[m, j, 0] + uy * DIR[m, j, 1] + uz * DIR[m, j, 2], -1.0), 1.0)
                            plume = jet * _interp1(math.acos(cs) * rad2deg, aspect_deg, aspect_share)
                        id2 = inv_four_pi / d2
                        f, pf = (base + plume) * id2, plume * id2
                        if f < to and d > ao:
                            continue
                        if bound and best_f[m, q] >= 0.0 and f <= best_f[m, q] \
                                and (best_cls[m, q] or (pf < classify * to and d > ao)) \
                                and (best_ident[m, q] or f - pf < identify * to):
                            continue
                        if axes_at[o] != m:
                            _axes(m, o, km, V, DIR, PING, s_start, body, every, at, active, wax, due)
                            axes_at[o] = m
                        for s in range(s_start[o], s_start[o + 1]):
                            if not due[s] or ux * wax[s, 0] + uy * wax[s, 1] + uz * wax[s, 2] < cosr[s]:
                                continue
                            if active[s]:
                                if d > reach[s]:
                                    continue
                                fs, pfs = 0.0, 0.0
                            else:
                                if f < thr[s]:
                                    continue
                                fs, pfs = f, pf
                            k += 1
                            if active[s]:
                                best_cls[m, q] = True
                            else:
                                if pfs >= classify * thr[s]:
                                    best_cls[m, q] = True
                                if fs - pfs >= identify * thr[s]:
                                    best_ident[m, q] = True
                            if fs > best_f[m, q] or (fs == best_f[m, q] and (d < best_d[m, q] or (d == best_d[m, q] and s < best_s[m, q]))):
                                best_s[m, q], best_f[m, q], best_d[m, q], best_p[m, q], best_act[m, q] = s, fs, d, pfs, active[s]
    return k


@jit
def fold(hm, hj, hs, hflux, hplume, hd, harr, hact, hr, hcls, hident, hold,
         k, s, flux, plume, d, arrive, act, r, n, cls, ident):
    """A side's sightings laid over its summary, in place, minute by minute (hm ascending; one per
    ship a minute: the brightest)."""
    for q in range(hm.shape[0]):
        j, m = hj[q], hm[q]
        if k[j] < 0 or k[j] < m - hold:
            n[j], cls[j], ident[j] = 1, hcls[q], hident[q]
        else:
            n[j] += 1
            cls[j] = cls[j] or hcls[q]
            ident[j] = ident[j] or hident[q]
        k[j], s[j], flux[j], plume[j], d[j], arrive[j], act[j] = m, hs[q], hflux[q], hplume[q], hd[q], harr[q], hact[q]
        r[j, 0], r[j, 1], r[j, 2] = hr[q, 0], hr[q, 1], hr[q, 2]


# ---- the relay: a side's chain of command as a tree, rooted at its fleet flagship ----------------
@jit
def _gap(R, t, a, b):
    dx, dy, dz = R[t, a, 0] - R[t, b, 0], R[t, a, 1] - R[t, b, 1], R[t, a, 2] - R[t, b, 2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


@jit
def _relayed(i, t, R, node_row, node_up, node_inv, at, vigils, flag, inv_fast, dnode, nstamp, drow, rstamp, path):
    k = at[i]
    if k < 0:
        return math.nan
    if rstamp[i] == t:
        return drow[i]
    if flag < 0:
        drow[i], rstamp[i] = 0.0, t
        return 0.0
    m = 0
    while k > 0 and nstamp[k] != t:
        path[m] = k
        m += 1
        k = node_up[k]
    for j in range(m - 1, -1, -1):
        q = path[j]
        up = node_up[q]
        dnode[q] = dnode[up] + _gap(R, t, node_row[q], node_row[up]) * node_inv[q]
        nstamp[q] = t
    best = dnode[at[i]]
    for v in range(vigils.shape[0]):
        w = vigils[v]
        via = (_gap(R, t, i, w) + _gap(R, t, w, flag)) * inv_fast
        if via < best:
            best = via
    if i == flag:
        best = 0.0
    drow[i], rstamp[i] = best, t
    return best


@jit
def relay_delays(R, ask, node_row, node_up, node_inv, at, vigils, flag, inv_fast):
    """Relay.delays_many, compiled."""
    T, n, N = R.shape[0], R.shape[1], node_row.shape[0]
    out = np.full((T, n), np.nan)
    dnode, nstamp, path = np.zeros(N), np.full(N, -1, dtype=np.int64), np.zeros(N, dtype=np.int64)
    drow, rstamp = np.zeros(n), np.full(n, -1, dtype=np.int64)
    for t in range(T):
        for q in range(ask.shape[0]):
            out[t, ask[q]] = _relayed(ask[q], t, R, node_row, node_up, node_inv, at, vigils, flag, inv_fast,
                                      dnode, nstamp, drow, rstamp, path)
    return out


@jit
def sightings(a, ts, R, V, best_s, best_f, best_d, best_p, best_act, best_cls, best_ident, tgt, srow, c,
              node_row, node_up, node_inv, at, vigils, flag, inv_fast):
    """A sweep's best sightings (kernels.sweep: minute x target, the brightest sensor or -1) as
    columns in minute order, then target."""
    T, Q, n, N = best_s.shape[0], best_s.shape[1], R.shape[1], node_row.shape[0]
    H = 0
    for t in range(T):
        for q in range(Q):
            if best_s[t, q] >= 0:
                H += 1
    hm, hj, hs = np.empty(H, dtype=np.int64), np.empty(H, dtype=np.int64), np.empty(H, dtype=np.int64)
    flux, plume, d, arrive = np.empty(H), np.empty(H), np.empty(H), np.empty(H)
    act, cls, ident = np.empty(H, dtype=np.bool_), np.empty(H, dtype=np.bool_), np.empty(H, dtype=np.bool_)
    r = np.empty((H, 3))
    dnode, nstamp, path = np.zeros(N), np.full(N, -1, dtype=np.int64), np.zeros(N, dtype=np.int64)
    drow, rstamp = np.zeros(n), np.full(n, -1, dtype=np.int64)
    h = 0
    for t in range(T):
        for q in range(Q):
            s = best_s[t, q]
            if s < 0:
                continue
            j = tgt[q]
            late = _relayed(srow[s], t, R, node_row, node_up, node_inv, at, vigils, flag, inv_fast,
                            dnode, nstamp, drow, rstamp, path)
            hm[h], hj[h], hs[h] = a + t, j, s
            flux[h], plume[h], d[h] = best_f[t, q], best_p[t, q], best_d[t, q]
            arrive[h] = ts[t] + (0.0 if math.isnan(late) else late)
            act[h], cls[h], ident[h] = best_act[t, q], best_cls[t, q], best_ident[t, q]
            lag = best_d[t, q] / c
            for x in range(3):
                r[h, x] = R[t, j, x] - V[t, j, x] * lag
            h += 1
    return hm, hj, hs, flux, plume, d, arrive, act, r, cls, ident


# ---- the timeline: what the step does not write at a block's samples ------------------------------
@jit
def _put1(dst, src, slots, rows):
    for a in range(slots.shape[0]):
        for q in range(rows.shape[0]):
            dst[slots[a], rows[q]] = src[rows[q]]


@jit
def _put3(dst, src, slots, rows):
    for a in range(slots.shape[0]):
        for q in range(rows.shape[0]):
            for x in range(3):
                dst[slots[a], rows[q], x] = src[rows[q], x]


@jit
def record(slots, scope, still, loose, held, whole, ts, TR, TV, TPROP, TDVS, TAIM, TTHRUST, TRNG, TCLOS, TETA1, TARRIVE,
           TDIR, THEAT, TCOLD, r, v, t, prop, dvs, aim, thrust, rng, clos, eta1, arrive, dirn, heat, cold):
    """Fleet._record's writes, compiled."""
    _put1(TARRIVE, arrive, slots, scope)
    _put3(TR, r, slots, loose)
    _put3(TV, v, slots, loose)
    _put1(TPROP, prop, slots, still)
    _put1(TDVS, dvs, slots, still)
    _put3(TAIM, aim, slots, still)
    _put1(TTHRUST, thrust, slots, still)
    _put1(TRNG, rng, slots, still)
    _put1(TCLOS, clos, slots, still)
    _put1(TETA1, eta1, slots, still)
    _put3(TDIR, dirn, slots, still)
    if whole:
        _put1(THEAT, heat, slots, still)
        _put1(TCOLD, cold, slots, still)
    for q in range(held.shape[0]):
        i = held[q]
        tb = t[i]
        for a in range(slots.shape[0]):
            if ts[a] > tb + 1e-6:
                s = slots[a]
                for x in range(3):
                    TR[s, i, x] = r[i, x] + v[i, x] * (ts[a] - tb)
                    TV[s, i, x] = v[i, x]


@jit
def station_track(TR, TV, slots, ts, rows, t0, r0, v0, t1, r1, v1):
    """Fleet._station_track, compiled."""
    for q in range(rows.shape[0]):
        i = rows[q]
        h = t1 - t0[q]
        if h <= 1e-6:
            continue
        for a in range(slots.shape[0]):
            if ts[a] <= t0[q] + 1e-6 or ts[a] > t1 + 1e-6:
                continue
            s = slots[a]
            u = (ts[a] - t0[q]) / h
            u2 = u * u
            u3 = u2 * u
            for x in range(3):
                TR[s, i, x] = (2 * u3 - 3 * u2 + 1) * r0[q, x] + (u3 - 2 * u2 + u) * h * v0[q, x] \
                    + (3 * u2 - 2 * u3) * r1[q, x] + (u3 - u2) * h * v1[q, x]
                TV[s, i, x] = ((6 * u2 - 6 * u) * r0[q, x] + (6 * u - 6 * u2) * r1[q, x]) / h \
                    + (3 * u2 - 4 * u + 1) * v0[q, x] + (3 * u2 - 2 * u) * v1[q, x]


@jit
def unit_steps(rows, owner, nu, X, B, gms, goal, thrust, kind, eta1, keep, lead_kind, eta, lo, hi, burn_max, share, close_min,
               keep_min):
    """Fleet._unit_steps, compiled."""
    want = np.full(nu, hi)
    for q in range(rows.shape[0]):
        i, u = rows[q], owner[q]
        dyn = np.inf
        for b in range(B.shape[0]):
            dx, dy, dz = X[i, 0] - B[b, 0], X[i, 1] - B[b, 1], X[i, 2] - B[b, 2]
            d2 = max(dx * dx + dy * dy + dz * dz, 1.0)
            dyn = min(dyn, math.sqrt(d2 ** 1.5 / gms[b]))
        want[u] = min(want[u], min(max(eta * dyn, lo), hi))
        if goal[i] or thrust[i] > 0 or kind[i] == lead_kind:
            want[u] = min(want[u], burn_max)
        if goal[i] and math.isfinite(eta1[i]):
            want[u] = min(want[u], max(share * eta1[i], keep_min if keep[i] else close_min))
    return want


# ---- the fleet's step: kernels.fly flies a unit (or several) through a block --------------------
SHIP, LEAD = 0, 1
STATION, FREE, DEAD = 0, 1, 2
BURN_NONE, BURN_GUIDED, BURN_G, BURN_THROTTLE = 0, 1, 2, 3


@jit
def _bodies_at(t, node_t0, node_h, NP, NV, B):
    y = (t - node_t0) / node_h
    k = int(math.floor(y))
    k = min(max(k, 0), NP.shape[0] - 2)
    u = y - k
    u2, u3 = u * u, u * u * u
    h00, h10, h01, h11 = 2 * u3 - 3 * u2 + 1, (u3 - 2 * u2 + u) * node_h, 3 * u2 - 2 * u3, (u3 - u2) * node_h
    for j in range(NP.shape[1]):
        for c in range(3):
            B[j, c] = h00 * NP[k, j, c] + h10 * NV[k, j, c] + h01 * NP[k + 1, j, c] + h11 * NV[k + 1, j, c]


@jit
def _grav(x, B, gm, oblate, oblate_k, oblate_E, out):
    ax = ay = az = 0.0
    for j in range(B.shape[0]):
        dx, dy, dz = x[0] - B[j, 0], x[1] - B[j, 1], x[2] - B[j, 2]
        r2 = dx * dx + dy * dy + dz * dz
        if r2 == 0.0:
            continue
        f = gm[j] / (r2 * math.sqrt(r2))
        ax -= f * dx
        ay -= f * dy
        az -= f * dz
    for k in range(oblate.shape[0]):
        j = oblate[k]
        dx, dy, dz = x[0] - B[j, 0], x[1] - B[j, 1], x[2] - B[j, 2]
        r2 = dx * dx + dy * dy + dz * dz
        if r2 == 0.0:
            continue
        E = oblate_E[k]
        l0 = dx * E[0, 0] + dy * E[1, 0] + dz * E[2, 0]
        l1 = dx * E[0, 1] + dy * E[1, 1] + dz * E[2, 1]
        l2 = dx * E[0, 2] + dy * E[1, 2] + dz * E[2, 2]
        f = oblate_k[k] / (r2 * r2 * math.sqrt(r2))
        q = 5.0 * l2 * l2 / r2
        g0, g1, g2 = -f * l0 * (1.0 - q), -f * l1 * (1.0 - q), -f * l2 * (3.0 - q)
        ax += E[0, 0] * g0 + E[0, 1] * g1 + E[0, 2] * g2
        ay += E[1, 0] * g0 + E[1, 1] * g1 + E[1, 2] * g2
        az += E[2, 0] * g0 + E[2, 1] * g1 + E[2, 2] * g2
    out[0], out[1], out[2] = ax, ay, az


@jit
def _track(k, t, r, v, tt, thrust, dry, prop, dirn, trk_kind, trk_row, trk_knots, trk_n, trk_t0, trk_dt,
           R, V, A, AJ, B, gm, oblate, oblate_k, oblate_E):
    AJ[0], AJ[1], AJ[2] = 0.0, 0.0, 0.0
    if trk_kind[k] == 1:
        j = trk_row[k]
        dt = t - tt[j]
        if thrust[j] > 0.0:
            mj = dry[j] + prop[j]
            if mj > 0.0:
                am = thrust[j] / mj
                AJ[0], AJ[1], AJ[2] = am * dirn[j, 0], am * dirn[j, 1], am * dirn[j, 2]
        for c in range(3):
            R[c] = r[j, c] + v[j, c] * dt
            V[c] = v[j, c]
        _grav(R, B, gm, oblate, oblate_k, oblate_E, A)
        if dt != 0.0:
            h2 = 0.5 * dt * dt
            R[0] += (A[0] + AJ[0]) * h2
            R[1] += (A[1] + AJ[1]) * h2
            R[2] += (A[2] + AJ[2]) * h2
            V[0] += (A[0] + AJ[0]) * dt
            V[1] += (A[1] + AJ[1]) * dt
            V[2] += (A[2] + AJ[2]) * dt
        return
    x = (t - trk_t0) / trk_dt
    i = int(math.floor(x))
    i = min(max(i, 0), trk_n[k] - 2)
    u = x - i
    m = max(i, 1)
    for c in range(3):
        a, b = trk_knots[k, i, c], trk_knots[k, i + 1, c]
        R[c] = a + (b - a) * u
        V[c] = (b - a) / trk_dt
        A[c] = (trk_knots[k, m + 1, c] - 2 * trk_knots[k, m, c] + trk_knots[k, m - 1, c]) / (trk_dt * trk_dt)


@jit
def _set_thrust(i, cx, cy, cz, n, prop, dry, fmax, ve, thrust, dirn, burn, bval, G0):
    if n <= 1e-9 or fmax[i] <= 0.0 or ve[i] <= 0.0 or prop[i] <= 0.0:
        thrust[i] = 0.0
        burn[i] = BURN_NONE
        return
    dirn[i, 0], dirn[i, 1], dirn[i, 2] = cx / n, cy / n, cz / n
    burn[i] = BURN_GUIDED
    bval[i] = n / G0
    thrust[i] = min(n * (dry[i] + prop[i]), fmax[i])


@jit
def _steer_flyer(i, t, h, r, v, tt, kind, mode, prop, dry, fmax, ve, thrust, dirn, acc, burn, bval,
                 gg, track, off, stand, hold, hashold, keep, lead, solo, amax, aim, rng, clos, eta1, arr_t,
                 trk_kind, trk_row, trk_knots, trk_n, trk_t0, trk_dt, trk_hold, R, V, A, AJ, P, gs,
                 B, gm, oblate, oblate_k, oblate_E, G0, brake, arrive_m, arrive_ms):
    _track(track[i], t, r, v, tt, thrust, dry, prop, dirn, trk_kind, trk_row, trk_knots, trk_n, trk_t0, trk_dt,
           R, V, A, AJ, B, gm, oblate, oblate_k, oblate_E)
    rx, ry, rz = R[0] + off[i, 0], R[1] + off[i, 1], R[2] + off[i, 2]
    if hashold[i]:
        ax_, ay_, az_ = rx + hold[i, 0], ry + hold[i, 1], rz + hold[i, 2]
    else:
        dx, dy, dz = rx - r[i, 0], ry - r[i, 1], rz - r[i, 2]
        n = math.sqrt(dx * dx + dy * dy + dz * dz)
        s = min(stand[i], n) / n if stand[i] > 0.0 and n > 1.0 else 0.0
        ax_, ay_, az_ = rx - dx * s, ry - dy * s, rz - dz * s
    if kind[i] == LEAD:
        a = min(gg[i] * G0, amax[i])
    else:
        m = dry[i] + prop[i]
        a = min(gg[i] * G0, fmax[i] / m if fmax[i] > 0.0 and ve[i] > 0.0 else 0.0)
    dx, dy, dz = ax_ - r[i, 0], ay_ - r[i, 1], az_ - r[i, 2]
    d = math.sqrt(dx * dx + dy * dy + dz * dz)
    if d > 0.0:
        ux, uy, uz = dx / d, dy / d, dz / d
    else:
        ux = uy = uz = 0.0
    qx, qy, qz = v[i, 0] - V[0], v[i, 1] - V[1], v[i, 2] - V[2]
    closing = qx * ux + qy * uy + qz * uz
    lx, ly, lz = qx - closing * ux, qy - closing * uy, qz - closing * uz
    aim[i, 0], aim[i, 1], aim[i, 2] = ax_, ay_, az_
    rng[i], clos[i] = d, closing
    eta1[i] = eta_1d(d, closing, math.sqrt(lx * lx + ly * ly + lz * lz), a)
    if d < arrive_m and qx * qx + qy * qy + qz * qz < arrive_ms * arrive_ms and not keep[i]:
        arr_t[i] = t
        if kind[i] == LEAD:
            # her ships fly the last of the way to their own places: the stop point plus their offset
            if trk_hold[track[i]]:
                hx, hy, hz = ax_ - rx, ay_ - ry, az_ - rz
            else:
                hx = hy = hz = 0.0
            for j in range(r.shape[0]):
                if lead[j] == i and mode[j] == FREE and not solo[j]:
                    solo[j] = True
                    hashold[j] = True
                    hold[j, 0], hold[j, 1], hold[j, 2] = hx, hy, hz
            mode[i] = DEAD
        else:
            mode[i] = STATION
            thrust[i] = 0.0
            burn[i] = BURN_NONE
            r[i, 0], r[i, 1], r[i, 2] = ax_, ay_, az_
            tt[i] = t
        return
    P[0], P[1], P[2] = ax_, ay_, az_
    _grav(P, B, gm, oblate, oblate_k, oblate_E, P)
    px, py, pz = P[0] - A[0], P[1] - A[1], P[2] - A[2]
    fx, fy, fz = gs[0] - A[0], gs[1] - A[1], gs[2] - A[2]
    if keep[i] and d <= max(2.0 * stand[i], 5e6):
        fx -= AJ[0]
        fy -= AJ[1]
        fz -= AJ[2]
    cx, cy, cz, n = _guide(ux, uy, uz, d, qx, qy, qz, fx, fy, fz,
                           math.sqrt(px * px + py * py + pz * pz), a, brake, max(2.0 * h, 4.0))
    if kind[i] == LEAD:
        acc[i, 0], acc[i, 1], acc[i, 2] = cx, cy, cz
    else:
        _set_thrust(i, cx, cy, cz, n, prop, dry, fmax, ve, thrust, dirn, burn, bval, G0)


@jit
def _burn(i, h, t1, prop, dry, fmax, ve, dvs, thrust, burn, bval, buntil, G0):
    F = thrust[i]
    dv = 0.0
    burned = 0.0
    if F > 0.0 and ve[i] > 0.0 and prop[i] > 0.0:
        m0 = dry[i] + prop[i]
        if (burn[i] == BURN_GUIDED or burn[i] == BURN_G) and F >= bval[i] * G0 * m0 * (1 - 1e-9):
            a = F / m0
            burned = min(h, ve[i] / a * math.log(m0 / dry[i]))
            m1 = m0 * math.exp(-a * burned / ve[i])
            dv = a * burned
        else:
            burned = min(h, prop[i] * ve[i] / F)
            m1 = m0 - F * burned / ve[i]
            dv = ve[i] * math.log(m0 / m1)
        prop[i] = max(0.0, m1 - dry[i])
        dvs[i] += dv
    m = dry[i] + prop[i]
    if burn[i] == BURN_GUIDED:
        thrust[i] = 0.0 if prop[i] <= 0.0 else min(bval[i] * G0 * m, fmax[i])
    elif burn[i] == BURN_G or burn[i] == BURN_THROTTLE:
        if t1 >= buntil[i] - 1e-6 or burned < h - 1e-6 or prop[i] <= 0.0:
            burn[i] = BURN_NONE
            thrust[i] = 0.0
        elif burn[i] == BURN_G:
            thrust[i] = min(bval[i] * G0 * m, fmax[i])
        else:
            thrust[i] = min(bval[i] * fmax[i], fmax[i])
    return dv


@jit
def fly(rows, T0, T1, base, steer_only,
        r, v, tt, kind, mode, prop, dry, fmax, ve, dvs, thrust, dirn, acc, burn, bval, buntil,
        goal, gg, track, off, stand, hold, hashold, keep, lead, solo, amax, aim, rng, clos, eta1, arr_t,
        trk_kind, trk_row, trk_knots, trk_n, trk_t0, trk_dt, trk_hold,
        node_t0, node_h, NP, NV, gm, oblate, oblate_k, oblate_E, rad,
        G0, brake, arrive_m, arrive_ms, form_t_steps, form_t_min, close_share, close_min, keep_min,
        smp_dt, smp_first, smp_slots, tl_r, tl_v, tl_prop, tl_dvs, tl_thrust, tl_aim, tl_rng, tl_clos, tl_eta1, tl_dir):
    """Fly the given rows (whole units: a formation's lead with its ships, or ships on their own)
    from T0 to T1, in steps of `base` that shrink to a fiftieth of the time left as an order
    closes in."""
    n = rows.shape[0]
    M = gm.shape[0]
    B = np.empty((M, 3))
    R, V, A, AJ, P = np.empty(3), np.empty(3), np.empty(3), np.empty(3), np.empty(3)
    g0 = np.zeros((n, 3))
    g1 = np.zeros((n, 3))
    kick = np.zeros((n, 3))
    at = np.full(r.shape[0], -1, dtype=np.int64)
    for k in range(n):
        at[rows[k]] = k
    t = T0
    first = True
    S = smp_slots.shape[0] if smp_dt > 0.0 else 0
    s = 0
    ns = smp_first
    while first or t < T1 - 1e-9:
        first = False
        end = min(T1, ns) if s < S else T1
        h = min(base, end - t) if not steer_only else base
        for k in range(n):
            i = rows[k]
            if mode[i] == FREE and goal[i] and (kind[i] == LEAD or lead[i] < 0 or solo[i] or mode[lead[i]] != FREE):
                if eta1[i] < 1e300:
                    h = min(h, max(close_share * eta1[i], keep_min if keep[i] else close_min))
        if not steer_only and end - t - h < 0.25 * h:
            h = end - t
        _bodies_at(t, node_t0, node_h, NP, NV, B)
        for k in range(n):
            i = rows[k]
            if mode[i] == FREE:
                _grav(r[i], B, gm, oblate, oblate_k, oblate_E, g0[k])
        # the leads, then the ships on their own
        for pas in range(2):
            for k in range(n):
                i = rows[k]
                if mode[i] != FREE or not goal[i]:
                    continue
                if pas == 0 and kind[i] != LEAD:
                    continue
                if pas == 1 and (kind[i] == LEAD or (lead[i] >= 0 and not solo[i] and mode[lead[i]] == FREE)):
                    continue
                _steer_flyer(i, t, h, r, v, tt, kind, mode, prop, dry, fmax, ve, thrust, dirn, acc, burn, bval,
                             gg, track, off, stand, hold, hashold, keep, lead, solo, amax, aim, rng, clos, eta1, arr_t,
                             trk_kind, trk_row, trk_knots, trk_n, trk_t0, trk_dt, trk_hold, R, V, A, AJ, P, g0[k],
                             B, gm, oblate, oblate_k, oblate_E, G0, brake, arrive_m, arrive_ms)
        # the ships in formation: their places on the lead
        T = max(form_t_steps * h, form_t_min)
        for k in range(n):
            i = rows[k]
            L = lead[i]
            if kind[i] != SHIP or mode[i] != FREE or not goal[i] or L < 0 or solo[i] or mode[L] != FREE:
                continue
            kl = at[L]
            cx = acc[L, 0] + g0[kl, 0] - g0[k, 0] + 2 * (r[L, 0] + off[i, 0] - r[i, 0]) / (T * T) + 2 * (v[L, 0] - v[i, 0]) / T
            cy = acc[L, 1] + g0[kl, 1] - g0[k, 1] + 2 * (r[L, 1] + off[i, 1] - r[i, 1]) / (T * T) + 2 * (v[L, 1] - v[i, 1]) / T
            cz = acc[L, 2] + g0[kl, 2] - g0[k, 2] + 2 * (r[L, 2] + off[i, 2] - r[i, 2]) / (T * T) + 2 * (v[L, 2] - v[i, 2]) / T
            m = dry[i] + prop[i]
            a = fmax[i] / m if fmax[i] > 0.0 and ve[i] > 0.0 else 0.0
            nn = math.sqrt(cx * cx + cy * cy + cz * cz)
            if nn > a:
                f = a / nn if nn > 0.0 else 0.0
                cx, cy, cz, nn = cx * f, cy * f, cz * f, a
            _set_thrust(i, cx, cy, cz, nn, prop, dry, fmax, ve, thrust, dirn, burn, bval, G0)
        if steer_only:
            return
        # kick, drift
        for k in range(n):
            i = rows[k]
            if mode[i] != FREE:
                continue
            if kind[i] == LEAD:
                for c in range(3):
                    v[i, c] += (g0[k, c] + acc[i, c]) * h / 2
                    r[i, c] += v[i, c] * h
                continue
            ux, uy, uz = dirn[i, 0], dirn[i, 1], dirn[i, 2]
            had = thrust[i] > 0.0
            dv = _burn(i, h, t + h, prop, dry, fmax, ve, dvs, thrust, burn, bval, buntil, G0)
            if not had:
                dv = 0.0
            kick[k, 0], kick[k, 1], kick[k, 2] = ux * dv, uy * dv, uz * dv
            for c in range(3):
                v[i, c] += g0[k, c] * h / 2 + kick[k, c] / 2
                r[i, c] += v[i, c] * h
        # and kick again, under gravity where they are now (on a surface, not under it)
        _bodies_at(t + h, node_t0, node_h, NP, NV, B)
        for k in range(n):
            i = rows[k]
            if mode[i] != FREE:
                continue
            _surface(r[i], v[i], B, rad, t + h, node_t0, node_h, NP, NV)
            _grav(r[i], B, gm, oblate, oblate_k, oblate_E, g1[k])
            if kind[i] == LEAD:
                for c in range(3):
                    v[i, c] += (g1[k, c] + acc[i, c]) * h / 2
            else:
                for c in range(3):
                    v[i, c] += g1[k, c] * h / 2 + kick[k, c] / 2
            tt[i] = t + h
        t += h
        if s < S and abs(t - ns) < 1e-6:
            t = ns
            slot = smp_slots[s]
            for k in range(n):
                i = rows[k]
                for c in range(3):
                    tl_r[slot, i, c] = r[i, c]
                    tl_v[slot, i, c] = v[i, c]
                    tl_aim[slot, i, c] = aim[i, c]
                    tl_dir[slot, i, c] = dirn[i, c]
                tl_prop[slot, i] = prop[i]
                tl_dvs[slot, i] = dvs[i]
                tl_thrust[slot, i] = thrust[i]
                tl_rng[slot, i] = rng[i]
                tl_clos[slot, i] = clos[i]
                tl_eta1[slot, i] = eta1[i]
            s += 1
            ns += smp_dt


@jit
def _sig6_val(v):
    if math.isfinite(v):
        if v == 0.0:
            return 0.0
        mag = math.floor(math.log10(abs(v)))
        scale = 10.0 ** (5.0 - mag)
        return round(v * scale) / scale
    return v


@jit
def sig6_flat(x):
    """Six significant figures, element-for-element (encode.sig6)."""
    n = x.shape[0]
    out = np.empty(n)
    for i in range(n):
        out[i] = _sig6_val(x[i])
    return out


@jit
def ship_figures(n, t, g0, free_mode, dry, pmax, fmax, ve, store, quiet, coldt,
                 prop, dvs, thrust, heat, cold, rad_w, quarters,
                 v, r, lead, mode, aim_in, off, arrive, eta1, rng_in, gg, clos,
                 has_seen, seen_s, sig_w, relay_s):
    """encode.ship_columns hot math + sig6, in one compiled pass."""
    S = np.empty((17, n))
    G = np.empty((4, n))
    vel = np.empty((n, 3))
    aim = np.empty((n, 3))
    burning = np.empty(n, dtype=np.bool_)
    eta_flown = np.empty(n, dtype=np.bool_)
    cold_out = np.empty(n)
    for i in range(n):
        d = dry[i]
        p = prop[i]
        m = d + p
        fm = fmax[i]
        vei = ve[i]
        th = thrust[i]
        drive = (fm > 0.0) and (vei > 0.0)
        pm = pmax[i]
        st = store[i]
        qt = quiet[i]
        ht = heat[i]
        ct = coldt[i]

        S[0, i] = _sig6_val(m / 1e3)
        S[1, i] = _sig6_val(d / 1e3)
        S[2, i] = _sig6_val(p / 1e3)
        S[3, i] = _sig6_val(p / pm if pm > 0.0 else 0.0)
        S[4, i] = _sig6_val((vei * math.log(m / d) if drive else 0.0) / 1e3)
        S[5, i] = _sig6_val(dvs[i] / 1e3)
        S[6, i] = _sig6_val((fm / m if drive else 0.0) / g0)
        S[7, i] = _sig6_val(th / m / g0)
        S[8, i] = _sig6_val(th / 1e6)
        S[9, i] = _sig6_val(0.5 * th * vei / 1e15)
        S[10, i] = _sig6_val(rad_w[i] / 1e6)
        S[11, i] = _sig6_val(ht / st if st > 0.0 else math.nan)
        S[12, i] = _sig6_val((st - ht) / (qt if qt > 0.0 else 1.0) / 3600.0 if ct > 0.0 else math.nan)
        if has_seen:
            S[13, i] = _sig6_val(seen_s[i])
            S[14, i] = _sig6_val(sig_w[i])
            S[15, i] = _sig6_val(relay_s[i])
        else:
            S[13, i] = math.nan
            S[14, i] = math.nan
            S[15, i] = math.nan
        S[16, i] = _sig6_val(float(quarters[i]))

        burning[i] = th > 0.0
        cold_out[i] = (1.0 if cold[i] > 0.5 else 0.0) if ct > 0.0 else math.nan
        vel[i, 0] = _sig6_val(v[i, 0] / 1e3)
        vel[i, 1] = _sig6_val(v[i, 1] / 1e3)
        vel[i, 2] = _sig6_val(v[i, 2] / 1e3)

        li = lead[i]
        alive = (li >= 0) and (mode[li] == free_mode)
        src = li if alive else i
        if alive:
            ax = aim_in[src, 0] + off[i, 0]
            ay = aim_in[src, 1] + off[i, 1]
            az = aim_in[src, 2] + off[i, 2]
            aim[i, 0], aim[i, 1], aim[i, 2] = ax, ay, az
            dx, dy, dz = ax - r[i, 0], ay - r[i, 1], az - r[i, 2]
            rn = math.sqrt(dx * dx + dy * dy + dz * dz)
        else:
            aim[i, 0], aim[i, 1], aim[i, 2] = aim_in[i, 0], aim_in[i, 1], aim_in[i, 2]
            rn = rng_in[i]
        ar = arrive[src]
        fin_ar = math.isfinite(ar)
        eta_flown[i] = fin_ar
        eta = ar - t if (fin_ar and ar > t) else eta1[src]
        G[0, i] = _sig6_val(gg[src])
        G[1, i] = _sig6_val(eta)
        G[2, i] = _sig6_val(rn / 1e3)
        G[3, i] = _sig6_val(clos[src] / 1e3)
    return S, G, vel, aim, burning, eta_flown, cold_out


@jit
def timeline_at(n, t, ta, tb, x, has_next, v_last, v_since, v_prev, v_nxt, v_ts, v_r, v_v, v_prop, v_dvs,
                rA, rB, vA, vB, propA, propB, dvsA, dvsB, heatA, heatB, coldA, dirA, dirB,
                aimA, aimB, thrA, thrB, rngA, rngB, closA, closB, etaA, etaB, arrA, arrB):
    """Timeline.at, compiled: Hermite positions/velocities, version lookup, and order-field mixing."""
    out_r = np.empty((n, 3))
    out_v = np.empty((n, 3))
    out_prop = np.empty(n)
    out_dvs = np.empty(n)
    out_heat = np.empty(n)
    out_cold = np.empty(n)
    out_dir = np.empty((n, 3))
    out_aim = np.empty((n, 3))
    out_thr = np.empty(n)
    out_rng = np.empty(n)
    out_clos = np.empty(n)
    out_eta = np.empty(n)
    out_arr = np.empty(n)
    vt = np.empty(n, dtype=np.int64)
    n_last = v_last.shape[0]
    ta_cut = ta - 1e-3 + 1e-6
    tb_cut = tb - 1e-3 + 1e-6
    t_cut = t + 1e-6
    for i in range(n):
        v0i = v_last[i] if i < n_last else 0
        vbi = v0i
        while vbi > 0 and v_since[vbi] > tb_cut:
            vbi = v_prev[vbi]
        vti = v0i
        while vti > 0 and v_since[vti] > t_cut:
            vti = v_prev[vti]
        vai = vti
        while vai > 0 and v_since[vai] > ta_cut:
            vai = v_prev[vai]
        vt[i] = vti

        t0 = ta
        t1 = tb
        r0x, r0y, r0z = rA[i, 0], rA[i, 1], rA[i, 2]
        r1x, r1y, r1z = rB[i, 0], rB[i, 1], rB[i, 2]
        v0x, v0y, v0z = vA[i, 0], vA[i, 1], vA[i, 2]
        v1x, v1y, v1z = vB[i, 0], vB[i, 1], vB[i, 2]
        p0, p1 = propA[i], propB[i]
        d0, d1 = dvsA[i], dvsB[i]

        for step in range(2):
            w = vti if step == 0 else v_nxt[vti]
            ts = v_ts[w]
            if ts >= t0 - 1e-6 and ts <= t_cut:
                t0 = ts
                r0x, r0y, r0z = v_r[w, 0], v_r[w, 1], v_r[w, 2]
                v0x, v0y, v0z = v_v[w, 0], v_v[w, 1], v_v[w, 2]
                p0, d0 = v_prop[w], v_dvs[w]
            if ts > t_cut and ts < t1:
                t1 = ts
                r1x, r1y, r1z = v_r[w, 0], v_r[w, 1], v_r[w, 2]
                v1x, v1y, v1z = v_v[w, 0], v_v[w, 1], v_v[w, 2]
                p1, d1 = v_prop[w], v_dvs[w]

        h = t1 - t0
        if h > 1e-9:
            u = (t - t0) / h
            u2 = u * u
            u3 = u2 * u
            h00 = 2.0 * u3 - 3.0 * u2 + 1.0
            h10 = (u3 - 2.0 * u2 + u) * h
            h01 = 3.0 * u2 - 2.0 * u3
            h11 = (u3 - u2) * h
            out_r[i, 0] = h00 * r0x + h10 * v0x + h01 * r1x + h11 * v1x
            out_r[i, 1] = h00 * r0y + h10 * v0y + h01 * r1y + h11 * v1y
            out_r[i, 2] = h00 * r0z + h10 * v0z + h01 * r1z + h11 * v1z
            dr = (6.0 * u2 - 6.0 * u) / h
            dv0 = 3.0 * u2 - 4.0 * u + 1.0
            dv1 = 3.0 * u2 - 2.0 * u
            out_v[i, 0] = dr * (r0x - r1x) + dv0 * v0x + dv1 * v1x
            out_v[i, 1] = dr * (r0y - r1y) + dv0 * v0y + dv1 * v1y
            out_v[i, 2] = dr * (r0z - r1z) + dv0 * v0z + dv1 * v1z
            out_prop[i] = p0 + (p1 - p0) * u
            out_dvs[i] = d0 + (d1 - d0) * u
        else:
            out_r[i, 0], out_r[i, 1], out_r[i, 2] = r0x, r0y, r0z
            out_v[i, 0], out_v[i, 1], out_v[i, 2] = v0x, v0y, v0z
            out_prop[i] = p0
            out_dvs[i] = d0

        out_heat[i] = heatA[i] + (heatB[i] - heatA[i]) * x
        out_cold[i] = coldA[i]
        dx = dirA[i, 0] + (dirB[i, 0] - dirA[i, 0]) * x
        dy = dirA[i, 1] + (dirB[i, 1] - dirA[i, 1]) * x
        dz = dirA[i, 2] + (dirB[i, 2] - dirA[i, 2]) * x
        dn = math.sqrt(dx * dx + dy * dy + dz * dz)
        if dn > 0.0:
            out_dir[i, 0], out_dir[i, 1], out_dir[i, 2] = dx / dn, dy / dn, dz / dn
        else:
            out_dir[i, 0], out_dir[i, 1], out_dir[i, 2] = dirA[i, 0], dirA[i, 1], dirA[i, 2]

        same = (vai == vti) and (vbi == vti)
        side = (vbi == vti) and has_next
        if same:
            out_aim[i, 0] = aimA[i, 0] + (aimB[i, 0] - aimA[i, 0]) * x
            out_aim[i, 1] = aimA[i, 1] + (aimB[i, 1] - aimA[i, 1]) * x
            out_aim[i, 2] = aimA[i, 2] + (aimB[i, 2] - aimA[i, 2]) * x
            out_thr[i] = thrA[i]
            out_rng[i] = rngA[i] + (rngB[i] - rngA[i]) * x
            out_clos[i] = closA[i] + (closB[i] - closA[i]) * x
            ea, eb = etaA[i], etaB[i]
            out_eta[i] = ea + (eb - ea) * x if (math.isfinite(ea) and math.isfinite(eb)) else eb
            out_arr[i] = arrA[i]
        elif side:
            out_aim[i, 0], out_aim[i, 1], out_aim[i, 2] = aimB[i, 0], aimB[i, 1], aimB[i, 2]
            out_thr[i] = thrB[i]
            out_rng[i] = rngB[i]
            out_clos[i] = closB[i]
            out_eta[i] = etaB[i]
            out_arr[i] = arrB[i]
        else:
            out_aim[i, 0], out_aim[i, 1], out_aim[i, 2] = aimA[i, 0], aimA[i, 1], aimA[i, 2]
            out_thr[i] = thrA[i]
            out_rng[i] = rngA[i]
            out_clos[i] = closA[i]
            out_eta[i] = etaA[i]
            out_arr[i] = arrA[i]
    return (out_r, out_v, out_prop, out_dvs, out_heat, out_cold, out_dir,
            out_aim, out_thr, out_rng, out_clos, out_eta, out_arr, vt)


@jit
def timeline_past(ts, rows, t0, dt, hi, max_samples, tl_r, tl_v, tl_thrust, tl_dir, tl_heat, tl_cold,
                  v_last, v_since, v_prev, v_mode):
    """Fleet.past, compiled: each row at her own moment ts."""
    m = rows.shape[0]
    out_r = np.empty((m, 3))
    out_v = np.empty((m, 3))
    out_thr = np.empty(m)
    out_dir = np.empty((m, 3))
    out_heat = np.empty(m)
    out_cold = np.empty(m)
    out_mode = np.empty(m, dtype=np.int8)
    n_last = v_last.shape[0]
    for q in range(m):
        i = rows[q]
        tq = ts[q]
        k = int(math.floor((tq - t0) / dt + 1e-9))
        if k > hi:
            k = hi
        ta = t0 + k * dt
        kb = k + 1 if k + 1 <= hi else hi
        tb = ta + dt if kb > k else ta
        sa = k % max_samples
        sb = kb % max_samples
        out_thr[q] = tl_thrust[sa, i]
        out_heat[q] = tl_heat[sa, i]
        out_cold[q] = tl_cold[sa, i]
        out_dir[q, 0] = tl_dir[sa, i, 0]
        out_dir[q, 1] = tl_dir[sa, i, 1]
        out_dir[q, 2] = tl_dir[sa, i, 2]
        v = v_last[i] if i < n_last else 0
        cut = ta + 1e-6
        while v > 0 and v_since[v] > cut:
            v = v_prev[v]
        out_mode[q] = v_mode[v]
        h = tb - ta
        if h > 1e-9:
            u = (tq - ta) / h
            u2 = u * u
            u3 = u2 * u
            h00 = 2.0 * u3 - 3.0 * u2 + 1.0
            h10 = (u3 - 2.0 * u2 + u) * h
            h01 = 3.0 * u2 - 2.0 * u3
            h11 = (u3 - u2) * h
            dr = (6.0 * u2 - 6.0 * u) / h
            dv0 = 3.0 * u2 - 4.0 * u + 1.0
            dv1 = 3.0 * u2 - 2.0 * u
            for c in range(3):
                r0, r1 = tl_r[sa, i, c], tl_r[sb, i, c]
                v0, v1 = tl_v[sa, i, c], tl_v[sb, i, c]
                out_r[q, c] = h00 * r0 + h10 * v0 + h01 * r1 + h11 * v1
                out_v[q, c] = dr * (r0 - r1) + dv0 * v0 + dv1 * v1
        else:
            d = tq - ta
            for c in range(3):
                r0, v0 = tl_r[sa, i, c], tl_v[sa, i, c]
                out_r[q, c] = r0 + v0 * d
                out_v[q, c] = v0
    return out_r, out_v, out_thr, out_dir, out_heat, out_cold, out_mode


def warm_up() -> None:
    """Compile (or load from the cache) every kernel now, so the first order does not wait."""
    if not HAVE_NUMBA:
        return
    z3, one = np.zeros((1, 3)), np.ones(1)
    gravity(z3 + 1.0, z3, one, np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros((0, 3, 3)), True)
    gravity_times((z3 + 1.0)[None], z3[None], one, np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros((0, 3, 3)), True)
    predict(np.zeros(3), np.zeros(3), 1.0, 0.0, 0.0, np.ones(3) * 1e3, np.zeros(3), True, np.zeros((2, 3)), 0.0, 600.0, 0.0,
            0.0, 600.0, np.zeros((3, 1, 3)), np.zeros((3, 1, 3)), np.zeros(1), np.zeros(1),
            0.9, 2000.0, 10.0, 0.02, 1.0, 120.0, 1200.0, 10, np.zeros(9))
    i1, f1, f3 = np.zeros(1, dtype=np.int64), np.zeros(1), np.zeros((1, 3))
    i2, b2 = np.zeros(2, dtype=np.int64), np.zeros((1, 2), dtype=np.bool_)
    T3 = np.zeros((1, 2, 3))
    q1, qb = np.zeros((1, 1)), np.zeros((1, 1), dtype=np.bool_)
    sweep(np.zeros(1, dtype=np.int64), T3, T3, T3, np.zeros((1, 2)), np.zeros((1, 2)), np.zeros((1, 2)), b2, np.zeros(2),
          np.zeros(2), np.zeros(2), np.array([0.0, 180.0]), np.array([1.0, 0.0]), 0.01, 4.0, np.array([0, 1]), i1.copy(),
          np.array([0, 1]), np.array([0, 0, 0]), f3, f1, f1, np.ones(1, dtype=np.int64), i1.copy(), np.zeros(1, dtype=np.bool_),
          f1, np.ones(1, dtype=np.int64), np.array([0, 1]), f1 + np.inf, f1.copy(), 4.0, 25.0, True, np.zeros((1, 1), dtype=np.int64), q1.copy(),
          q1.copy(), q1.copy(), qb.copy(), qb.copy(), qb.copy())
    fold(i1, i1, i1, f1, f1, f1, f1, np.zeros(1, dtype=np.bool_), f3, np.zeros(1, dtype=np.bool_), np.zeros(1, dtype=np.bool_),
         60, i2.copy() - 1, i2.copy(), np.zeros(2), np.zeros(2), np.zeros(2), np.zeros(2), np.zeros(2, dtype=np.bool_),
         np.zeros((2, 3)), i2.copy(), np.zeros(2, dtype=np.bool_), np.zeros(2, dtype=np.bool_))
    tree = (np.array([1, 0]), np.array([-1, 0]), np.array([0.0, 1.0]), np.array([1, 0]), np.zeros(0, dtype=np.int64), 1, 1.0)
    relay_delays(T3, i2.copy(), *tree)
    sightings(0, f1, T3, T3, np.zeros((1, 1), dtype=np.int64), q1, q1, q1, qb, qb, qb, i1.copy(), i2.copy(), 3e8, *tree)
    unit_steps(i1.copy(), i1.copy(), 1, f3, f3 + 1.0, f1 + 1.0, np.zeros(1, dtype=np.bool_), f1, np.zeros(1, dtype=np.int8),
               f1, np.zeros(1, dtype=np.bool_), 1, 0.005, 10.0, 600.0, 60.0, 0.02, 1.0, 10.0)
    T1, T13 = np.zeros((2, 2)), np.zeros((2, 2, 3))
    station_track(T13, T13.copy(), i1.copy(), f1 + 60.0, i1.copy(), f1.copy(), np.zeros((1, 3)), np.zeros((1, 3)), 120.0,
                  np.zeros((1, 3)), np.zeros((1, 3)))
    record(i1.copy(), i1.copy(), i1.copy(), i1.copy(), i1.copy(), True, f1, T13, T13.copy(), T1, T1.copy(), T13.copy(),
           T1.copy(), T1.copy(), T1.copy(), T1.copy(), T1.copy(), T13.copy(), T1.copy(), T1.copy(), np.zeros((2, 3)),
           np.zeros((2, 3)), np.zeros(2), *(np.zeros(2) for _ in range(2)), np.zeros((2, 3)),
           *(np.zeros(2) for _ in range(5)), np.zeros((2, 3)), np.zeros(2), np.zeros(2))
    from . import salvo
    salvo._envelope(1e6, 1e-12, 0.025)
    salvo._count_hits(np.zeros((1, 1, 2)), np.zeros((1, 1, 2)), 0.0, 0.0, 1.0, 1.0, 1.0, 1.0)
    sig6_flat(np.ones(2))
    ship_figures(1, 0.0, 9.80665, 1, one, one, one, one, one, one, one,
                 f1, f1, f1, f1, f1, f1, np.zeros(1, dtype=np.int8),
                 f3, f3, i1, np.zeros(1, dtype=np.int8), f3, f3, f1, f1, f1, f1, f1,
                 False, f1, f1, f1)
    timeline_at(1, 0.0, 0.0, 60.0, 0.0, True, i1, f1, i1, i1, f1, f3, f3, f1, f1,
                f3, f3, f3, f3, f1, f1, f1, f1, f1, f1, f1, f3, f3,
                f3, f3, f1, f1, f1, f1, f1, f1, f1, f1, f1, f1)
    timeline_past(f1, i1, 0.0, 60.0, 0, 2, T13, T13, T1, T13, T1, T1, i1, f1, i1, np.zeros(1, dtype=np.int8))
