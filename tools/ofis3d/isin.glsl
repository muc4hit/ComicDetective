#version 430
// isin.glsl — Dedektif ofisinin ışın izleyicisi (path tracer). Ekran kartında çalışır.
// Her piksel için ışık ışınları odanın içinde sektirilir; gölgeler, yansımalar ve lambaların
// duvarlara vuran rengi bu yüzden gerçektir. Yalnızca görsel üretirken kullanılır (uygulama içinde çalışmaz).
layout(local_size_x = 8, local_size_y = 8) in;

struct Prim {            // Tek bir parça (kutu, küre, silindir/koni)
    vec4 c0;             // dönüş matrisinin 1. sütunu, w: merkez x
    vec4 c1;             // 2. sütun, w: merkez y
    vec4 c2;             // 3. sütun, w: merkez z
    vec4 size;           // yarı boylar (koni: alt yarıçap, yarı yükseklik, üst yarıçap), w: tür
    vec4 color;          // renk, w: pürüzlülük
    vec4 emit;           // ışıma, w: malzeme
    vec4 tex;            // doku dikdörtgeni (u0, v0, u1, v1)
    vec4 misc;           // x: dokulu yüz, y: pah, z: nesne no, w: ışık listesinde mi
};
struct Group { vec4 lo; vec4 hi; };   // BVH düğümü. lo.w: kutuya girilmezse atlanacak düğüm, hi.w: parça no (-1: ara düğüm)

layout(std430, binding = 0) readonly buffer P { Prim prims[]; };
layout(std430, binding = 1) readonly buffer G { Group groups[]; };
layout(std430, binding = 2) readonly buffer L { vec4 lights[]; };   // xyz merkez, w yarıçap  +  renk
layout(rgba32f, binding = 0) uniform image2D accum;
layout(rgba32f, binding = 1) uniform image2D gbuf;
uniform sampler2D atlas;

uniform int ngroups, nlights, frame, spp, pass_kind;
uniform vec2 res;
uniform vec3 eye0, eye1, look0, look1;
uniform float fov0, fov1, aperture, focus;

uint seed;
float rnd() {
    seed = seed * 747796405u + 2891336453u;
    uint w = ((seed >> ((seed >> 28u) + 4u)) ^ seed) * 277803737u;
    w = (w >> 22u) ^ w;
    return float(w) / 4294967296.0;
}
float hash(vec3 p) { p = fract(p * vec3(443.897, 441.423, 437.195)); p += dot(p, p.yzx + 19.19); return fract((p.x + p.y) * p.z); }
float noise(vec3 p) {
    vec3 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(hash(i), hash(i + vec3(1, 0, 0)), f.x), mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x), f.y),
               mix(mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x), mix(hash(i + vec3(0, 1, 1)), hash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}
float fbm(vec3 p) { return noise(p) * 0.5 + noise(p * 2.03) * 0.25 + noise(p * 4.1) * 0.125 + noise(p * 8.2) * 0.0625; }

struct Hit { float t; vec3 n; vec3 lp; vec3 ln; int id; };

bool slab(vec3 ro, vec3 inv, vec3 lo, vec3 hi, float tmax) {
    vec3 a = (lo - ro) * inv, b = (hi - ro) * inv;
    vec3 mn = min(a, b), mx = max(a, b);
    float t0 = max(max(mn.x, mn.y), mn.z), t1 = min(min(mx.x, mx.y), mx.z);
    return t1 >= max(t0, 0.0) && t0 < tmax;
}

void testPrim(int i, vec3 ro, vec3 rd, inout Hit h, bool shadow) {
    Prim p = prims[i];
    int mat = int(p.emit.w);
    if (shadow && (mat == 10 || p.misc.w > 0.5)) return;       // cam ve lambalar gölge yapmaz
    vec3 c = vec3(p.c0.w, p.c1.w, p.c2.w);
    mat3 R = mat3(p.c0.xyz, p.c1.xyz, p.c2.xyz);
    vec3 o = (ro - c) * R, d = rd * R;                          // yerel eksenlere çevir
    int kind = int(p.size.w);
    vec3 hs = p.size.xyz;
    if (kind == 0) {
        vec3 inv = 1.0 / d;
        vec3 a = -inv * o, k = abs(inv) * hs;
        vec3 t1 = a - k, t2 = a + k;
        float tn = max(max(t1.x, t1.y), t1.z), tf = min(min(t2.x, t2.y), t2.z);
        if (tn > tf || tf < 1e-4) return;
        bool inside = tn < 1e-4;
        float t = inside ? tf : tn;
        if (t >= h.t) return;
        vec3 ln = inside ? step(t2.xyz, vec3(tf)) * sign(d) : -sign(d) * step(vec3(tn), t1.xyz);
        h.t = t; h.lp = o + d * t; h.ln = ln; h.n = R * ln; h.id = i;
    } else if (kind == 1) {
        float b = dot(o, d), q = b * b - dot(o, o) + hs.x * hs.x;
        if (q < 0.0) return;
        q = sqrt(q);
        float t = -b - q;
        if (t < 1e-4) t = -b + q;
        if (t < 1e-4 || t >= h.t) return;
        h.t = t; h.lp = o + d * t; h.ln = h.lp / hs.x; h.n = R * h.ln; h.id = i;
    } else {
        float rb = hs.x, rt = hs.z, hy = hs.y;
        float k = (rt - rb) / (2.0 * hy), rm = (rt + rb) * 0.5;
        float A = d.x * d.x + d.z * d.z - k * k * d.y * d.y;
        float r0 = rm + k * o.y;
        float B = o.x * d.x + o.z * d.z - k * d.y * r0;
        float C = o.x * o.x + o.z * o.z - r0 * r0;
        float q = B * B - A * C;
        if (q > 0.0 && abs(A) > 1e-9) {
            q = sqrt(q);
            for (int s = 0; s < 2; s++) {
                float t = (s == 0 ? -B - q : -B + q) / A;
                float y = o.y + d.y * t;
                if (t > 1e-4 && t < h.t && abs(y) <= hy && rm + k * y > 0.0) {
                    vec3 lp = o + d * t;
                    h.t = t; h.lp = lp; h.ln = normalize(vec3(lp.x, -k * (rm + k * y), lp.z)); h.n = R * h.ln; h.id = i;
                }
            }
        }
        for (int s = -1; s <= 1 && kind == 2; s += 2) {
            float t = (float(s) * hy - o.y) / d.y;
            if (t > 1e-4 && t < h.t) {
                vec3 lp = o + d * t;
                float r = s < 0 ? rb : rt;
                if (lp.x * lp.x + lp.z * lp.z < r * r) { h.t = t; h.lp = lp; h.ln = vec3(0, s, 0); h.n = R * h.ln; h.id = i; }
            }
        }
    }
}

Hit trace(vec3 ro, vec3 rd, float tmax, bool shadow) {
    Hit h; h.t = tmax; h.id = -1;
    vec3 inv = 1.0 / rd;
    for (int g = 0; g < ngroups;) {
        vec4 lo = groups[g].lo, hi = groups[g].hi;
        if (!slab(ro, inv, lo.xyz, hi.xyz, h.t)) { g = int(lo.w); continue; }
        if (hi.w >= 0.0) { testPrim(int(hi.w), ro, rd, h, shadow); if (shadow && h.id >= 0) return h; }
        g++;
    }
    return h;
}

// Yüzeyin dokusu ve rengi
void surface(Hit h, Prim p, vec3 wp, out vec3 albedo, out float rough, out vec3 emit, inout vec3 n) {
    albedo = p.color.rgb; rough = p.color.w; emit = p.emit.rgb;
    int mat = int(p.emit.w), kind = int(p.size.w);
    vec3 hs = p.size.xyz, lp = h.lp;
    int face = int(p.misc.x);
    if (face > 0) {
        vec2 uv; bool on = false;
        if (kind == 1) {                                        // küre: enlem / boylam
            vec3 q = normalize(lp);
            uv = vec2(atan(q.x, q.z) / 6.2831853 + 0.5, 0.5 - asin(clamp(q.y, -1.0, 1.0)) / 3.14159265); on = true;
        } else if (kind >= 2) {
            uv = vec2(atan(lp.x, lp.z) / 6.2831853 + 0.5, 0.5 - lp.y / (2.0 * hs.y)); on = true;
        } else if ((face == 1 || face == 3) && h.ln.z > 0.5) { uv = vec2(lp.x / hs.x, -lp.y / hs.y) * 0.5 + 0.5; on = true; }
        else if ((face == 2) && h.ln.y > 0.5) { uv = vec2(lp.x / hs.x, lp.z / hs.z) * 0.5 + 0.5; on = true; }
        else if (face == 4 && abs(h.ln.x) > 0.5) { uv = vec2(-lp.z * sign(h.ln.x) / hs.z, -lp.y / hs.y) * 0.5 + 0.5; on = true; }
        if (on) {
            vec4 t = textureLod(atlas, mix(p.tex.xy, p.tex.zw, uv), 0.0);
            vec3 tc = pow(t.rgb, vec3(2.2));
            albedo = mix(albedo, tc, t.a);
            emit *= tc;
        } else emit = vec3(0);
    }
    if (mat == 1) {                                             // ahşap: damar en uzun eksen boyunca
        vec3 q = lp;
        if (hs.x >= hs.y && hs.x >= hs.z) q = lp.yxz; else if (hs.z >= hs.y) q = lp.xzy;
        q += p.misc.z * 3.7 + float(h.id) * 1.31;
        float g = fbm(vec3(q.x * 26.0, q.y * 1.6, q.z * 26.0));
        float r = sin((q.x + q.z) * 70.0 + g * 9.0) * 0.5 + 0.5;
        albedo *= mix(0.62, 1.18, g) * mix(0.86, 1.06, r);
        rough = mix(rough, rough + 0.12, g);
    } else if (mat == 2) {                                      // mantar
        float g = noise(wp * 240.0), b = noise(wp * 90.0 + 7.0);
        albedo *= mix(0.72, 1.16, g) * mix(0.86, 1.06, b);
        if (noise(wp * 160.0 + 31.0) > 0.80) albedo *= 0.60;
    } else if (mat == 3) {                                      // duvar kâğıdı: şerit + baskı noktaları
        float u = abs(n.z) > 0.5 ? wp.x : wp.z;
        float stripe = smoothstep(0.46, 0.5, abs(fract(u * 2.6) - 0.5) * 1.0);
        vec2 g = vec2(u, wp.y) * 26.0; g = mat2(0.7071, 0.7071, -0.7071, 0.7071) * g;
        float d = length(fract(g) - 0.5);
        float dotSize = 0.34 * clamp((wp.y - 0.9) / 2.4, 0.0, 1.0);
        albedo *= mix(1.0, 0.80, smoothstep(dotSize + 0.03, dotSize - 0.03, d));
        albedo = mix(albedo, albedo * 1.35, stripe * 0.5);
    } else if (mat == 4) {                                      // parke
        float row = floor(wp.x / 0.17), off = hash(vec3(row, 1, 2)) * 1.7;
        float col = floor((wp.z + off) / 1.5);
        float id = hash(vec3(row, col, 5));
        float g = fbm(vec3(wp.x * 22.0 + id * 40.0, id * 9.0, wp.z * 1.7));
        albedo *= mix(0.60, 1.20, id) * mix(0.70, 1.12, g);
        float e = min(abs(fract(wp.x / 0.17) - 0.5), 0.5), f = abs(fract((wp.z + off) / 1.5) - 0.5);
        if (e > 0.485 || f > 0.4985) albedo *= 0.25;
        rough += 0.15 * g;
    } else if (mat == 5) {                                      // halı / kumaş
        albedo *= mix(0.7, 1.1, noise(wp * 420.0));
    } else if (mat == 6) {                                      // boyalı metal
        albedo *= mix(0.90, 1.05, fbm(wp * 9.0)); rough *= mix(0.8, 1.25, noise(wp * 30.0));
    } else if (mat == 8) {                                      // kâğıt
        albedo *= mix(0.93, 1.02, fbm(wp * 60.0));
    } else if (mat == 9) {                                      // kitap sırtı: bantlar
        float v = lp.y / hs.y, id = hash(vec3(float(h.id), 3, 1));
        if (h.ln.y > 0.5) albedo = vec3(0.75, 0.68, 0.52);
        else if (abs(v) > 0.80 || abs(v - 0.35 * (id - 0.2)) < 0.10 + 0.18 * id) albedo = mix(albedo, id > 0.5 ? vec3(0.95, 0.85, 0.55) : vec3(0.06), 0.82);
    }
    float bv = p.misc.y;                                        // pahlı kenar: ışığı yakalar
    if (bv > 0.0 && kind == 0) {
        vec3 d = hs - abs(lp), w = clamp(1.0 - d / bv, 0.0, 1.0) * (1.0 - abs(h.ln));
        mat3 R = mat3(p.c0.xyz, p.c1.xyz, p.c2.xyz);
        n = normalize(n + R * (sign(lp) * w * w * 0.9));
    }
}

vec3 cosine(vec3 n) {
    float a = 6.2831853 * rnd(), z = rnd() * 2.0 - 1.0, r = sqrt(max(0.0, 1.0 - z * z));
    return normalize(n + vec3(r * cos(a), r * sin(a), z) * 0.9999);
}
vec3 ball() { float a = 6.2831853 * rnd(), z = rnd() * 2.0 - 1.0, r = sqrt(max(0.0, 1.0 - z * z)); return vec3(r * cos(a), r * sin(a), z); }

void camera(vec2 px, float s, out vec3 ro, out vec3 rd) {
    vec3 e = mix(eye0, eye1, s), l = mix(look0, look1, s);
    vec3 f = normalize(l - e), r = normalize(cross(f, abs(f.y) > 0.999 ? vec3(0, 0, -1) : vec3(0, 1, 0))), u = cross(r, f);
    float k = tan(radians(mix(fov0, fov1, s)) * 0.5);           // yatay görüş açısı
    vec2 q = (px / res * 2.0 - 1.0) * vec2(k, -k * res.y / res.x);
    rd = normalize(f + r * q.x + u * q.y); ro = e;
    if (aperture > 0.0) {
        vec3 fp = e + rd * (focus / dot(rd, f));
        float a = 6.2831853 * rnd(), m = sqrt(rnd()) * aperture;
        ro = e + (r * cos(a) + u * sin(a)) * m;
        rd = normalize(fp - ro);
    }
}

vec3 radiance(vec3 ro, vec3 rd) {
    vec3 sum = vec3(0), thr = vec3(1);
    bool direct = true;
    for (int b = 0; b < 6; b++) {
        Hit h = trace(ro, rd, 60.0, false);
        if (h.id < 0) break;
        Prim p = prims[h.id];
        vec3 wp = ro + rd * h.t, n = h.n, gn = h.n;
        if (dot(n, rd) > 0.0) { n = -n; gn = -gn; }
        vec3 alb, em; float rough;
        surface(h, p, wp, alb, rough, em, n);
        if (direct || p.misc.w < 0.5) sum += thr * (b == 0 ? em : min(em, vec3(4.0)));
        int mat = int(p.emit.w);
        if (mat == 10) {                                        // ince cam
            float F = 0.04 + 0.96 * pow(1.0 - abs(dot(gn, rd)), 5.0);
            if (rnd() < F) { rd = reflect(rd, gn); ro = wp + gn * 1e-3; } else { thr *= alb; ro = wp + rd * 1e-3; }
            direct = true; continue;
        }
        if (p.misc.w > 0.5) break;                              // lambanın kendisi
        float F = mix(0.04, 1.0, pow(1.0 - max(0.0, dot(n, -rd)), 5.0)) * (1.0 - rough);
        bool metal = mat == 7;
        if (metal || rnd() < F) {
            vec3 d = normalize(reflect(rd, n) + ball() * rough * rough * 0.9);
            if (dot(d, gn) <= 0.0) d = reflect(d, gn);
            if (metal) thr *= alb;
            rd = d; ro = wp + gn * 1e-3; direct = true; continue;
        }
        thr *= alb;
        ro = wp + gn * 1e-3;
        int k0 = b == 0 ? 0 : min(int(rnd() * float(nlights)), nlights - 1), k1 = b == 0 ? nlights : k0 + 1;
        float many = b == 0 ? 1.0 : float(nlights);             // ilk sekmede bütün lambalar, sonra rastgele biri
        for (int k = k0; k < k1; k++) {
            vec4 lc = lights[k * 2], le = lights[k * 2 + 1];
            vec3 to = lc.xyz - ro; float d2 = dot(to, to), r2 = lc.w * lc.w;
            if (d2 <= r2 * 1.01) continue;
            vec3 q = lc.xyz + ball() * lc.w;
            vec3 d = q - ro; float dist = length(d); d /= dist;
            float cosv = dot(n, d);
            if (cosv <= 0.0 || dot(gn, d) <= 0.0) continue;
            if (trace(ro, d, dist - 2e-3, true).id >= 0) continue;
            sum += min(thr * le.rgb * cosv * r2 / d2 * many, vec3(b == 0 ? 50.0 : 2.5));
        }
        rd = cosine(n);
        if (dot(rd, gn) <= 0.0) rd = reflect(rd, gn);
        direct = false;
        if (b > 2) { float q = clamp(max(thr.r, max(thr.g, thr.b)), 0.05, 0.95); if (rnd() > q) break; thr /= q; }
    }
    return sum;
}

void main() {
    ivec2 px = ivec2(gl_GlobalInvocationID.xy);
    if (px.x >= int(res.x) || px.y >= int(res.y)) return;
    seed = uint(px.x) * 1973u + uint(px.y) * 9277u + uint(frame) * 26699u + 1u;
    rnd(); rnd();
    vec3 ro, rd;
    if (pass_kind == 1) {                                       // mürekkep çizgileri için: yüzey yönü, derinlik, nesne
        camera(vec2(px) + 0.5, 0.5, ro, rd);
        float far = 0.0; Hit h; vec3 thr;
        for (int i = 0; i < 5; i++) { h = trace(ro, rd, 60.0, false); if (h.id < 0 || int(prims[h.id].emit.w) != 10) break; far += h.t; ro += rd * (h.t + 1e-3); }
        imageStore(gbuf, px, h.id < 0 ? vec4(0, 0, 60, -1) : vec4(h.n.x + h.n.y * 0.37, h.n.z, far + h.t, float(h.id)));
        return;
    }
    vec3 c = vec3(0);
    for (int s = 0; s < spp; s++) {
        camera(vec2(px) + vec2(rnd(), rnd()), rnd(), ro, rd);
        vec3 v = radiance(ro, rd);
        if (any(isnan(v)) || any(isinf(v))) v = vec3(0);
        c += min(v, vec3(12.0));
    }
    vec4 old = frame == 0 ? vec4(0) : imageLoad(accum, px);
    imageStore(accum, px, old + vec4(c, float(spp)));
}
