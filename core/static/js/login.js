/* ============ 卡通角色交互引擎（登录 / 注册共用） ============ */
(function () {
    'use strict';

    const chars = Array.from(document.querySelectorAll('.char'));
    if (!chars.length) return;

    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

    // 每角色瞳孔最大偏移（参考原版）
    const MAX_DIST = { purple: 5, black: 4, orange: 5, yellow: 5 };

    const mouse = { x: window.innerWidth / 2, y: window.innerHeight / 2 };
    window.addEventListener('mousemove', (e) => { mouse.x = e.clientX; mouse.y = e.clientY; });

    let mode = 'idle';

    // ---------- 头部转向 + 脸偏移 + 瞳孔 ----------
    function pupilOffset(eye, maxDist, force) {
        if (force) {
            const a = Math.atan2(force.y, force.x);
            return { x: Math.cos(a) * maxDist, y: Math.sin(a) * maxDist };
        }
        const r = eye.getBoundingClientRect();
        const cx = r.left + r.width / 2;
        const cy = r.top + r.height / 2;
        const dx = mouse.x - cx, dy = mouse.y - cy;
        const dist = Math.min(Math.sqrt(dx * dx + dy * dy), maxDist);
        const ang = Math.atan2(dy, dx);
        return { x: Math.cos(ang) * dist, y: Math.sin(ang) * dist };
    }

    function renderChar(char) {
        const name = char.dataset.char;
        const face = char.querySelector('.face');

        // 头部 skewX + 脸偏移（参考原版公式）
        const r = char.getBoundingClientRect();
        const cx = r.left + r.width / 2;
        const cy = r.top + r.height / 3;
        const X = mouse.x - cx, Y = mouse.y - cy;

        let skew = clamp(-X / 120, -6, 6);
        let faceX = clamp(X / 20, -15, 15);
        let faceY = clamp(Y / 30, -10, 10);

        // 聚焦账号：身体前倾
        if (mode === 'curious') { skew = skew * 1.5 + 8; faceX += 6; }
        // 密码可见：身体摆正
        if (mode === 'peek') { skew = 0; }

        char.style.transform = 'skewX(' + skew + 'deg)';
        face.style.transform = 'translate(' + faceX + 'px, ' + faceY + 'px)';

        // 密码可见时眼睛强制看向表单方向（右 + 下）
        const force = (mode === 'peek') ? { x: 1, y: 0.7 } : null;

        char.querySelectorAll('.eye').forEach((eye) => {
            const pupil = eye.querySelector('.pupil');
            if (!pupil) return;
            const p = pupilOffset(eye, MAX_DIST[name], force);
            pupil.style.transform = 'translate(' + p.x + 'px, ' + p.y + 'px)';
        });
    }

    function renderAll() {
        chars.forEach(renderChar);
    }

    // ---------- 表情状态机 ----------
    function setFace(m) {
        mode = m;
        chars.forEach((char) => {
            const name = char.dataset.char;
            const eyes = char.querySelectorAll('.eye');
            const mouth = char.querySelector('.mouth');

            char.classList.remove('shake', 'bounce');
            if (name === 'purple') char.classList.toggle('grow', m === 'peek');

            eyes.forEach((eye) => {
                eye.classList.remove('happy', 'sad', 'blink');
                if (m === 'success') eye.classList.add('happy');
                if (m === 'fail') eye.classList.add('sad');
            });

            mouth.className = 'mouth';
            if (m === 'curious') mouth.classList.add('open');
            if (m === 'success') mouth.classList.add('smile');
            if (m === 'fail') mouth.classList.add('frown');

            if (m === 'fail') char.classList.add('shake');
            if (m === 'success') char.classList.add('bounce');
        });
        renderAll();
    }

    // ---------- 随机眨眼（每 3~7 秒） ----------
    chars.forEach((char) => {
        const name = char.dataset.char;
        const eyes = char.querySelectorAll('.eye');
        const schedule = () => {
            const delay = Math.random() * 4000 + 3000;
            setTimeout(() => {
                eyes.forEach((e) => e.classList.add('blink'));
                setTimeout(() => {
                    eyes.forEach((e) => e.classList.remove('blink'));
                    schedule();
                }, 150);
            }, delay);
        };
        schedule();
    });

    // 鼠标移动持续渲染
    window.addEventListener('mousemove', renderAll);

    // ---------- 账号输入聚焦 → 好奇 ----------
    const username = document.getElementById('username');
    if (username) {
        username.addEventListener('focus', () => setFace('curious'));
        username.addEventListener('blur', () => { if (mode === 'curious') setFace('idle'); });
    }

    // ---------- 显示密码 → 偷看 ----------
    const password = document.getElementById('password');
    const toggle = document.getElementById('toggle-password');
    if (password && toggle) {
        let visible = false;
        toggle.addEventListener('click', () => {
            visible = !visible;
            password.type = visible ? 'text' : 'password';
            toggle.classList.toggle('active', visible);
            setFace(visible ? 'peek' : 'idle');
        });
    }

    // ---------- 单击唱歌 / 双击合唱 ----------
    const NOTES = ['♪', '♫', '♬'];
    const singTimers = {};

    function spawnNote(char) {
        const note = document.createElement('span');
        note.className = 'note';
        note.textContent = NOTES[Math.floor(Math.random() * NOTES.length)];
        char.appendChild(note);
        setTimeout(() => note.remove(), 1400);
    }

    function sing(char) {
        const name = char.dataset.char;
        if (singTimers[name]) clearInterval(singTimers[name]);
        const mouth = char.querySelector('.mouth');
        let open = true;
        mouth.classList.add('open');
        spawnNote(char);

        singTimers[name] = setInterval(() => {
            open = !open;
            mouth.classList.toggle('open', open);
        }, 260);

        setTimeout(() => {
            clearInterval(singTimers[name]);
            delete singTimers[name];
            mouth.classList.remove('open');
            setFace('idle');
        }, 1500);
    }

    chars.forEach((char) => {
        let clickTimer = null;
        char.addEventListener('click', () => {
            if (clickTimer) {
                clearTimeout(clickTimer);
                clickTimer = null;
                chars.forEach((c) => sing(c));     // 双击合唱
            } else {
                clickTimer = setTimeout(() => {
                    clickTimer = null;
                    sing(char);                    // 单击独唱
                }, 250);
            }
        });
    });

    // ---------- 登录结果反馈（AJAX） ----------
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        const errorBox = document.getElementById('error-box');
        const loginBtn = document.getElementById('login-btn');

        const showError = (msg) => { errorBox.textContent = msg; errorBox.hidden = false; };
        const clearError = () => { errorBox.hidden = true; errorBox.textContent = ''; };

        loginForm.addEventListener('submit', (e) => {
            e.preventDefault();
            clearError();
            loginBtn.disabled = true;

            fetch(loginForm.action, {
                method: 'POST',
                body: new FormData(loginForm),
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
            })
                .then((r) => r.json())
                .then((json) => {
                    if (json.ok) {
                        setFace('success');
                        setTimeout(() => { window.location.href = json.redirect; }, 1400);
                    } else {
                        showError(json.error || '登录失败');
                        setFace('fail');
                        setTimeout(() => setFace('idle'), 1600);
                    }
                })
                .catch(() => {
                    showError('网络错误，请重试');
                    setFace('fail');
                    setTimeout(() => setFace('idle'), 1600);
                })
                .finally(() => { loginBtn.disabled = false; });
        });

        const forgot = document.getElementById('forgot');
        if (forgot) {
            forgot.addEventListener('click', (e) => {
                e.preventDefault();
                showError('请联系网咖管理员重置密码');
                setFace('curious');
                setTimeout(() => setFace('idle'), 1500);
            });
        }
    }

    // 初始化
    setFace('idle');
})();
