/* Two-slot equirectangular renderer. Projection matches Pannellum 2.5.6 (MIT).
 * Angles are in degrees. Textures are uploaded in strips so animation keeps running. */
function createPanoRenderer(canvas) {
    const gl = canvas.getContext('webgl', { alpha: false, antialias: false });
    if (!gl) throw new Error('WebGL is not available');
    const maxSize = gl.getParameter(gl.MAX_TEXTURE_SIZE);
    const nextFrame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));

    const VERTEX = `
        attribute vec2 a_pos; varying vec2 v_pos;
        void main() { v_pos = a_pos; gl_Position = vec4(a_pos, 0.0, 1.0); }`;
    const FRAGMENT = `
        precision highp float;
        uniform float u_aspect, u_yaw, u_pitch, u_focal, u_roll, u_alpha;
        uniform sampler2D u_image;
        varying vec2 v_pos;
        const float PI = 3.14159265358979323846;
        void main() {
            float x = v_pos.x * u_aspect, y = v_pos.y;
            float rx = x * cos(u_roll) - y * sin(u_roll);
            float ry = x * sin(u_roll) + y * cos(u_roll);
            float a = u_focal * cos(u_pitch) - ry * sin(u_pitch);
            float root = sqrt(rx * rx + a * a);
            float lambda = atan(rx / root, a / root) + u_yaw;
            float phi = atan((ry * cos(u_pitch) + u_focal * sin(u_pitch)) / root);
            lambda = mod(lambda + PI, PI * 2.0) - PI;
            vec2 uv = vec2(lambda / (2.0 * PI) + 0.5, 0.5 - phi / PI);
            gl_FragColor = vec4(texture2D(u_image, uv).rgb, u_alpha);
        }`;

    function compile(type, source) {
        const shader = gl.createShader(type);
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
        return shader;
    }
    const program = gl.createProgram();
    gl.attachShader(program, compile(gl.VERTEX_SHADER, VERTEX));
    gl.attachShader(program, compile(gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
    const position = gl.getAttribLocation(program, 'a_pos');
    gl.enableVertexAttribArray(position);
    gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
    const uniform = {};
    for (const n of ['aspect', 'yaw', 'pitch', 'focal', 'roll', 'alpha']) uniform[n] = gl.getUniformLocation(program, 'u_' + n);

    const slots = [0, 1].map(() => ({ texture: gl.createTexture(), url: null, ready: false, token: 0 }));

    /* Load url into slot 0 or 1. Resolves true when ready, false if a newer load replaced it. */
    async function load(slot, url, stripHeight = 256) {
        const s = slots[slot];
        const token = ++s.token;
        s.ready = false;
        s.url = url;
        const response = await fetch(url);
        if (!response.ok) throw new Error(`HTTP ${response.status} for ${url}`);
        const blob = await response.blob();
        let bitmap = await createImageBitmap(blob);
        if (bitmap.width > maxSize) {
            bitmap.close();
            bitmap = await createImageBitmap(blob, { resizeWidth: maxSize, resizeHeight: maxSize / 2, resizeQuality: 'high' });
        }
        const { width, height } = bitmap;
        try {
            if (token !== s.token) return false;
            gl.bindTexture(gl.TEXTURE_2D, s.texture);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, width, height, 0, gl.RGB, gl.UNSIGNED_BYTE, null);
            for (let y = 0; y < height; y += stripHeight) {
                const strip = await createImageBitmap(bitmap, 0, y, width, Math.min(stripHeight, height - y));
                if (token !== s.token) { strip.close(); return false; }
                gl.bindTexture(gl.TEXTURE_2D, s.texture);   // drawing rebinds between frames
                gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, y, gl.RGB, gl.UNSIGNED_BYTE, strip);
                strip.close();
                await nextFrame();
            }
            const error = gl.getError();
            if (error !== gl.NO_ERROR) throw new Error('WebGL error ' + error);
            s.ready = true;
            return true;
        } finally {
            bitmap.close();
        }
    }

    /* Same horizon correction as Pannellum: turns a level view into image coordinates. */
    function applyHorizon(pitch, yaw, hp, hr) {
        const { sin, cos } = Math, clamp = v => Math.max(-1, Math.min(1, v));
        const x = cos(hr) * sin(pitch) * sin(hp) + cos(pitch) * (cos(hp) * cos(yaw) + sin(hr) * sin(hp) * sin(yaw));
        const y = -sin(pitch) * sin(hr) + cos(pitch) * cos(hr) * sin(yaw);
        const z = cos(hr) * cos(hp) * sin(pitch) + cos(pitch) * (-cos(yaw) * sin(hp) + cos(hp) * sin(hr) * sin(yaw));
        const newPitch = Math.asin(clamp(z)), newYaw = Math.atan2(y, x);
        const v = [cos(pitch) * (sin(hr) * sin(hp) * cos(yaw) - cos(hp) * sin(yaw)),
                   cos(pitch) * cos(hr) * cos(yaw),
                   cos(pitch) * (cos(hp) * sin(hr) * cos(yaw) + sin(yaw) * sin(hp))];
        const w = [-cos(newPitch) * sin(newYaw), cos(newPitch) * cos(newYaw)];
        let roll = Math.acos(clamp((v[0] * w[0] + v[1] * w[1]) / (Math.hypot(...v) * Math.hypot(...w))));
        if (v[2] < 0) roll = 2 * Math.PI - roll;
        return [newPitch, newYaw, roll];
    }

    function drawSlot(slot, view, alpha) {
        const rad = Math.PI / 180;
        let pitch = view.pitch * rad, yaw = view.yaw * rad, roll = 0;
        if (view.horizonPitch || view.horizonRoll) {
            [pitch, yaw, roll] = applyHorizon(pitch, yaw, (view.horizonPitch || 0) * rad, (view.horizonRoll || 0) * rad);
        }
        const aspect = gl.drawingBufferWidth / gl.drawingBufferHeight;
        gl.bindTexture(gl.TEXTURE_2D, slots[slot].texture);
        gl.uniform1f(uniform.aspect, aspect);
        gl.uniform1f(uniform.yaw, yaw);
        gl.uniform1f(uniform.pitch, pitch);
        gl.uniform1f(uniform.roll, roll);
        gl.uniform1f(uniform.focal, aspect / Math.tan(view.hfov * rad / 2));
        gl.uniform1f(uniform.alpha, alpha);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
    }

    /* from/to: {slot, view}. mix runs 0..1 during a transition; omit `to` when idle. */
    function draw(from, to, mix = 0) {
        const width = Math.round(canvas.clientWidth * devicePixelRatio);
        const height = Math.round(canvas.clientHeight * devicePixelRatio);
        if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
        gl.viewport(0, 0, width, height);
        gl.disable(gl.BLEND);
        drawSlot(from.slot, from.view, 1);
        if (to && mix > 0) {
            gl.enable(gl.BLEND);
            gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
            drawSlot(to.slot, to.view, Math.min(1, mix));
        }
    }

    return { load, draw, isReady: slot => slots[slot].ready, urlOf: slot => slots[slot].url, maxSize };
}
