'use strict';
// Area-of-effect geometry shared by the DM dashboard and the player app.
// Mirrors game/rules.py (area_shape / point_in_shape / creature_in_shape) so previews match the server.
// Units are table millimetres; cw = one grid square in mm (1 square = 5 ft = 1.5 m).

const RulesGeo = (() => {
    const CONE_HALF = Math.atan(0.5);   // a Cone is as wide as it is far from its origin

    function footprint(size) { return Math.max(1, Math.round(size || 1)); }

    function areaShape(area, origin, originSize, pt, selfRange, cw) {
        const size = area.size_sq * cw;
        const n = Math.max(originSize || 1, 1);
        if (area.shape === 'emanation' || ((area.shape === 'sphere' || area.shape === 'cylinder') && selfRange && !pt)) {
            return { type: 'circle', ox: origin.x, oy: origin.y, radius: size + n * cw / 2 };
        }
        if (!pt) return null;
        if (area.shape === 'sphere' || area.shape === 'cylinder') {
            return { type: 'circle', ox: Math.round(pt.x / cw) * cw, oy: Math.round(pt.y / cw) * cw, radius: size };
        }
        const th = Math.atan2(pt.y - origin.y, pt.x - origin.x);
        if (area.shape === 'cone') return { type: 'cone', ox: origin.x, oy: origin.y, theta: th, len: size, half: CONE_HALF };
        if (area.shape === 'line') return { type: 'line', ox: origin.x, oy: origin.y, theta: th, len: size, width: (area.width_sq || 1) * cw };
        if (area.shape === 'cube') {
            if (selfRange) {
                const h = n * cw / 2;
                return { type: 'line', ox: origin.x + Math.cos(th) * h, oy: origin.y + Math.sin(th) * h, theta: th, len: size, width: size };
            }
            return { type: 'square', ox: Math.round(pt.x / cw) * cw, oy: Math.round(pt.y / cw) * cw, half: size / 2 };
        }
        return null;
    }

    function pointInShape(sh, x, y) {
        const dx = x - sh.ox, dy = y - sh.oy;
        if (sh.type === 'circle') return Math.hypot(dx, dy) <= sh.radius + 0.01;
        if (sh.type === 'square') return Math.abs(dx) <= sh.half + 0.01 && Math.abs(dy) <= sh.half + 0.01;
        const along = dx * Math.cos(sh.theta) + dy * Math.sin(sh.theta);
        const across = -dx * Math.sin(sh.theta) + dy * Math.cos(sh.theta);
        if (sh.type === 'line') return along >= -0.01 && along <= sh.len + 0.01 && Math.abs(across) <= sh.width / 2 + 0.01;
        if (Math.hypot(dx, dy) > sh.len || along <= 0) return false;
        return Math.abs(Math.atan2(across, along)) <= sh.half + 0.001;
    }

    // Caught if any part of its space is inside: sample a 3x3 grid across the footprint.
    function creatureInShape(sh, x, y, size, cw) {
        const h = footprint(size) * cw / 2 * 0.9;
        for (const fx of [-1, 0, 1]) for (const fy of [-1, 0, 1]) if (pointInShape(sh, x + fx * h, y + fy * h)) return true;
        return false;
    }

    // Squares between two creatures (2024 grid: diagonals cost 1; adjacent = 1 square).
    function distSq(ax, ay, asz, bx, by, bsz, cw) {
        const reach = (footprint(asz) + footprint(bsz)) / 2 * cw;
        const gap = Math.max(Math.abs(ax - bx) - reach, Math.abs(ay - by) - reach, 0);
        return Math.floor(gap / cw + 0.5) + 1;
    }

    // Trace a shape on a canvas; toX/toY map mm to pixels, scale = pixels per mm.
    function tracePath(ctx, s, toX, toY, scale) {
        ctx.beginPath();
        if (s.type === 'cone') {
            ctx.moveTo(toX(s.ox), toY(s.oy));
            ctx.arc(toX(s.ox), toY(s.oy), s.len * scale, s.theta - s.half, s.theta + s.half);
            ctx.closePath();
        } else if (s.type === 'line') {
            const c = Math.cos(s.theta), si = Math.sin(s.theta), hw = s.width / 2;
            const pts = [[0, -hw], [s.len, -hw], [s.len, hw], [0, hw]].map(([a, b]) => [s.ox + a * c - b * si, s.oy + a * si + b * c]);
            pts.forEach(([x, y], i) => i ? ctx.lineTo(toX(x), toY(y)) : ctx.moveTo(toX(x), toY(y)));
            ctx.closePath();
        } else if (s.type === 'square') {
            ctx.rect(toX(s.ox - s.half), toY(s.oy - s.half), s.half * 2 * scale, s.half * 2 * scale);
        } else {
            ctx.arc(toX(s.ox), toY(s.oy), s.radius * scale, 0, Math.PI * 2);
        }
    }

    return { CONE_HALF, footprint, areaShape, pointInShape, creatureInShape, distSq, tracePath };
})();
