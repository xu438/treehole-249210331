(() => {
    "use strict";

    const API = "api/messages";
    const MAX_CONTENT_LENGTH = 200;
    const MAX_NICKNAME_LENGTH = 20;
    const AUTO_REFRESH_MS = 30000;

    const AVATAR_THEMES = [
        { bg: "#d7e3d0", ink: "#355642" },
        { bg: "#f2dccf", ink: "#8a4b32" },
        { bg: "#e7ddc4", ink: "#6e5930" },
        { bg: "#d9e2e6", ink: "#3b5962" },
        { bg: "#e6d9e5", ink: "#654764" },
        { bg: "#dfe4cf", ink: "#52613a" },
    ];
    const PROVINCE_COLORS = ["#7b9a7e", "#c17c5d", "#b89a5b", "#6f8fa0", "#9a82a0", "#a37a6b"];
    const PROVINCE_EXCLUDES = new Set(["", "未知", "本地/内网"]);
    const PROVINCE_TILTS = ["-1.2deg", "0.8deg", "-0.4deg", "1deg", "0deg"];

    const $ = (selector, root = document) => root.querySelector(selector);

    const els = {
        form: $("#messageForm"),
        nickname: $("#nicknameInput"),
        content: $("#msgInput"),
        charCount: $("#charCount"),
        formError: $("#formError"),
        sendBtn: $("#sendBtn"),
        sendBtnLabel: $(".send-btn-label"),
        composeCard: $(".compose-card"),
        feedSummary: $("#feedSummary"),
        refreshBtn: $("#refreshBtn"),
        retryBtn: $("#retryBtn"),
        loadingState: $("#loadingState"),
        errorState: $("#errorState"),
        errorText: $("#errorText"),
        emptyState: $("#emptyState"),
        msgList: $("#msgList"),
        template: $("#messageTemplate"),
        statMessages: $("#statMessages"),
        statLikes: $("#statLikes"),
        statProvinces: $("#statProvinces"),
        provinceBoard: $("#provinceBoard"),
        toast: $("#toast"),
    };

    const state = {
        messages: [],
        loading: true,
        error: null,
        sending: false,
    };

    let loadVersion = 0;
    let toastTimer = null;

    function textLength(value) {
        return Array.from(value).length;
    }

    function isRealProvince(value) {
        return typeof value === "string" && !PROVINCE_EXCLUDES.has(value.trim());
    }

    function normalizeMessage(raw) {
        if (!raw || typeof raw !== "object") {
            return null;
        }
        const id = Number(raw.id);
        if (!Number.isInteger(id) || id <= 0) {
            return null;
        }
        const likesValue = Number(raw.likes);
        return {
            id,
            nickname: String(raw.nickname || "匿名同学"),
            content: String(raw.content ?? ""),
            time: String(raw.time ?? ""),
            likes: Number.isFinite(likesValue) ? Math.max(0, Math.floor(likesValue)) : 0,
            province: String(raw.province || "未知"),
        };
    }

    async function fetchJSON(url, options = {}) {
        const headers = { Accept: "application/json", ...(options.headers || {}) };
        if (options.body && !headers["Content-Type"]) {
            headers["Content-Type"] = "application/json";
        }

        let response;
        try {
            response = await fetch(url, {
                credentials: "same-origin",
                ...options,
                headers,
            });
        } catch (networkError) {
            throw new Error("网络开了小差，请检查网络后再试。");
        }

        let data = null;
        try {
            data = await response.json();
        } catch (parseError) {
            data = null;
        }

        if (!response.ok) {
            const message = data && typeof data.error === "string"
                ? data.error
                : `请求失败（${response.status}），请稍后再试。`;
            throw new Error(message);
        }
        return data;
    }

    function showToast(message, type = "success") {
        window.clearTimeout(toastTimer);
        els.toast.textContent = message;
        els.toast.classList.toggle("is-error", type === "error");
        els.toast.classList.add("is-visible");
        toastTimer = window.setTimeout(() => {
            els.toast.classList.remove("is-visible");
        }, 3200);
    }

    function clearFormError() {
        els.formError.hidden = true;
        els.formError.textContent = "";
        els.nickname.removeAttribute("aria-invalid");
        els.content.removeAttribute("aria-invalid");
    }

    function showFormError(message, field = null) {
        els.formError.textContent = message;
        els.formError.hidden = false;
        els.nickname.removeAttribute("aria-invalid");
        els.content.removeAttribute("aria-invalid");

        if (field) {
            field.setAttribute("aria-invalid", "true");
            field.focus();
        }

        els.composeCard.classList.remove("shake");
        void els.composeCard.offsetWidth;
        els.composeCard.classList.add("shake");
    }

    function updateCharCount() {
        const length = textLength(els.content.value);
        els.charCount.textContent = `${length} / ${MAX_CONTENT_LENGTH}`;
    }

    function formatTime(value) {
        const match = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})/.exec(value);
        if (!match) {
            return value || "时间未知";
        }
        return `${match[1]}.${match[2]}.${match[3]} ${match[4]}:${match[5]}`;
    }

    function avatarTheme(nickname) {
        let hash = 0;
        for (const char of Array.from(nickname)) {
            hash = (hash * 31 + char.codePointAt(0)) >>> 0;
        }
        return AVATAR_THEMES[hash % AVATAR_THEMES.length];
    }

    function formatStat(value) {
        return new Intl.NumberFormat("zh-CN").format(value);
    }

    function describeLikeButton(button, message) {
        button.setAttribute("aria-label", `为 ${message.nickname} 的留言点赞，当前 ${message.likes} 个赞`);
    }

    function renderFeed() {
        const hasMessages = state.messages.length > 0;
        const showLoading = !hasMessages && state.loading;
        const showError = !hasMessages && !state.loading && Boolean(state.error);
        const showEmpty = !hasMessages && !state.loading && !state.error;

        els.loadingState.hidden = !showLoading;
        els.errorState.hidden = !showError;
        els.emptyState.hidden = !showEmpty;
        els.msgList.hidden = !hasMessages;

        if (showLoading) {
            els.feedSummary.textContent = "正在听听树洞里的声音……";
        } else if (showError) {
            els.feedSummary.textContent = "树洞暂时没有回应";
            els.errorText.textContent = `哎呀，树洞里的风有点大：${state.error}`;
        } else if (showEmpty) {
            els.feedSummary.textContent = "还没有留言，等你写下第一封。";
        } else if (hasMessages) {
            els.feedSummary.textContent = `${state.messages.length} 份心事正在这里安静躺着，给喜欢的留言一个回响吧。`;
        }

        els.msgList.setAttribute("aria-busy", String(state.loading));
        renderMessageList();
    }

    function renderMessageList() {
        const fragment = document.createDocumentFragment();

        state.messages.forEach((message) => {
            const node = els.template.content.firstElementChild.cloneNode(true);
            const avatarEl = $(".avatar", node);
            const nicknameEl = $(".nickname", node);
            const timeEl = $(".message-time", node);
            const provinceEl = $(".province-text", node);
            const contentEl = $(".message-content", node);
            const likeBtn = $(".like-btn", node);
            const likeCountEl = $(".like-count", node);
            const deleteBtn = $(".delete-btn", node);
            const numberEl = $(".message-number", node);

            node.dataset.id = String(message.id);
            nicknameEl.textContent = message.nickname;
            contentEl.textContent = message.content;

            const firstChar = Array.from(message.nickname.trim())[0] || "树";
            avatarEl.textContent = firstChar.toUpperCase();
            const theme = avatarTheme(message.nickname);
            avatarEl.style.setProperty("--avatar-bg", theme.bg);
            avatarEl.style.setProperty("--avatar-ink", theme.ink);

            timeEl.textContent = formatTime(message.time);
            timeEl.dateTime = message.time ? message.time.replace(" ", "T") : "";
            timeEl.title = message.time;

            provinceEl.textContent = message.province || "未知";
            $(".province-badge", node).title = `留言来源：${message.province || "未知"}`;

            likeBtn.dataset.id = String(message.id);
            likeCountEl.textContent = String(message.likes);
            describeLikeButton(likeBtn, message);

            deleteBtn.dataset.id = String(message.id);
            deleteBtn.setAttribute("aria-label", `删除 ${message.nickname} 的这条留言`);

            numberEl.textContent = `NO. ${String(message.id).padStart(3, "0")}`;

            fragment.appendChild(node);
        });

        els.msgList.replaceChildren(fragment);
    }

    function renderStats() {
        const totalLikes = state.messages.reduce((sum, message) => sum + message.likes, 0);
        const provinces = new Set(
            state.messages.map((message) => message.province.trim()).filter(isRealProvince)
        );

        els.statMessages.textContent = formatStat(state.messages.length);
        els.statLikes.textContent = formatStat(totalLikes);
        els.statProvinces.textContent = formatStat(provinces.size);
    }

    function renderProvinceBoard() {
        const counts = new Map();
        state.messages.forEach((message) => {
            const province = message.province.trim();
            if (!isRealProvince(province)) {
                return;
            }
            counts.set(province, (counts.get(province) || 0) + 1);
        });

        els.provinceBoard.replaceChildren();
        if (counts.size === 0) {
            const placeholder = document.createElement("p");
            placeholder.className = "province-empty";
            placeholder.textContent = "还没有远方来信。把网站分享给同学，第一封带着省份的留言就会出现在这里。";
            els.provinceBoard.appendChild(placeholder);
            return;
        }

        const entries = Array.from(counts.entries()).sort(
            (a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "zh-CN")
        );

        entries.forEach(([province, count], index) => {
            const chip = document.createElement("span");
            chip.className = "province-chip";
            chip.style.setProperty("--chip-color", PROVINCE_COLORS[index % PROVINCE_COLORS.length]);
            chip.style.setProperty("--tilt", PROVINCE_TILTS[index % PROVINCE_TILTS.length]);

            const dot = document.createElement("span");
            dot.className = "chip-dot";
            dot.setAttribute("aria-hidden", "true");

            const name = document.createElement("strong");
            name.textContent = province;

            const countEl = document.createElement("small");
            countEl.textContent = `${count} 封来信`;

            chip.append(dot, name, countEl);
            els.provinceBoard.appendChild(chip);
        });
    }

    function renderAll() {
        renderFeed();
        renderStats();
        renderProvinceBoard();
    }

    async function loadMessages({ silent = false } = {}) {
        const version = ++loadVersion;
        if (!silent) {
            state.loading = true;
            state.error = null;
            renderFeed();
        }

        try {
            const data = await fetchJSON(API, { cache: "no-store" });
            if (version !== loadVersion) {
                return false;
            }
            if (!Array.isArray(data)) {
                throw new Error("返回的数据格式不正确。");
            }
            state.messages = data.map(normalizeMessage).filter(Boolean);
            state.loading = false;
            state.error = null;
            renderAll();
            return true;
        } catch (error) {
            if (version !== loadVersion) {
                return false;
            }
            if (silent) {
                showToast(`刷新失败：${error.message || "请稍后再试。"}`, "error");
            } else {
                state.loading = false;
                state.error = error.message || "请稍后再试。";
                renderFeed();
            }
            return false;
        }
    }

    function setSending(sending) {
        state.sending = sending;
        els.sendBtn.disabled = sending;
        els.sendBtnLabel.textContent = sending ? "正在投递…" : "投进树洞";
    }

    async function handleSubmit(event) {
        event.preventDefault();
        if (state.sending) {
            return;
        }

        clearFormError();
        const nickname = els.nickname.value.trim();
        const content = els.content.value.trim();

        if (!nickname) {
            showFormError("请先填写你的昵称，再投递这份心事。", els.nickname);
            return;
        }
        if (textLength(nickname) > MAX_NICKNAME_LENGTH) {
            showFormError(`昵称不能超过 ${MAX_NICKNAME_LENGTH} 个字符。`, els.nickname);
            return;
        }
        if (!content) {
            showFormError("留言内容还是空的，写下一句话再投进树洞吧。", els.content);
            return;
        }
        if (textLength(content) > MAX_CONTENT_LENGTH) {
            showFormError(`留言内容不能超过 ${MAX_CONTENT_LENGTH} 个字符。`, els.content);
            return;
        }

        setSending(true);
        try {
            const created = await fetchJSON(API, {
                method: "POST",
                body: JSON.stringify({ nickname, content }),
            });
            const normalized = normalizeMessage(created);
            if (!normalized) {
                await loadMessages();
                throw new Error("留言已发送，但返回的数据格式不正确，请刷新查看。");
            }

            els.form.reset();
            updateCharCount();
            state.messages.unshift(normalized);
            state.loading = false;
            state.error = null;
            renderAll();
            showToast("你的心事已经被树洞收好啦。");
        } catch (error) {
            showFormError(error.message || "留言发送失败，请稍后再试。");
        } finally {
            setSending(false);
        }
    }

    async function handleLike(button) {
        const id = Number(button.dataset.id);
        if (!Number.isInteger(id) || button.disabled) {
            return;
        }

        button.disabled = true;
        try {
            const data = await fetchJSON(`${API}/${id}/like`, { method: "POST" });
            const likes = Number(data && data.likes);
            if (!Number.isFinite(likes)) {
                throw new Error("点赞结果格式不正确，请稍后再试。");
            }

            const message = state.messages.find((item) => item.id === id);
            if (message) {
                message.likes = Math.max(0, Math.floor(likes));
            }

            const currentButton = els.msgList.querySelector(`.like-btn[data-id="${id}"]`);
            if (currentButton) {
                $(".like-count", currentButton).textContent = String(Math.max(0, Math.floor(likes)));
                if (message) {
                    describeLikeButton(currentButton, message);
                }
                currentButton.classList.remove("is-popping");
                void currentButton.offsetWidth;
                currentButton.classList.add("is-popping");
                window.setTimeout(() => currentButton.classList.remove("is-popping"), 520);
            }
            renderStats();
        } catch (error) {
            showToast(error.message || "点赞失败，请再试一次。", "error");
        } finally {
            button.disabled = false;
        }
    }

    async function handleDelete(button) {
        const id = Number(button.dataset.id);
        if (!Number.isInteger(id) || button.disabled) {
            return;
        }
        if (!window.confirm("确定要删除这条留言吗？删除后无法恢复。")) {
            return;
        }

        button.disabled = true;
        try {
            await fetchJSON(`${API}/${id}`, { method: "DELETE" });
            state.messages = state.messages.filter((message) => message.id !== id);
            renderAll();
            showToast("这条留言已经离开了树洞。");
        } catch (error) {
            button.disabled = false;
            showToast(error.message || "删除失败，请稍后再试。", "error");
        }
    }

    function bindEvents() {
        els.form.addEventListener("submit", handleSubmit);

        els.content.addEventListener("input", updateCharCount);
        [els.nickname, els.content].forEach((field) => {
            field.addEventListener("input", () => {
                field.removeAttribute("aria-invalid");
                if (!els.formError.hidden) {
                    clearFormError();
                }
            });
        });

        els.msgList.addEventListener("click", (event) => {
            const target = event.target;
            if (!(target instanceof Element)) {
                return;
            }
            const button = target.closest("button");
            if (!button || !els.msgList.contains(button)) {
                return;
            }
            if (button.classList.contains("like-btn")) {
                handleLike(button);
            } else if (button.classList.contains("delete-btn")) {
                handleDelete(button);
            }
        });

        els.retryBtn.addEventListener("click", () => loadMessages());

        els.refreshBtn.addEventListener("click", async () => {
            if (els.refreshBtn.disabled || state.sending) {
                return;
            }
            els.refreshBtn.disabled = true;
            els.refreshBtn.classList.add("is-spinning");
            try {
                await loadMessages({ silent: state.messages.length > 0 });
            } finally {
                els.refreshBtn.disabled = false;
                els.refreshBtn.classList.remove("is-spinning");
            }
        });

        window.setInterval(() => {
            if (document.hidden || state.sending) {
                return;
            }
            loadMessages({ silent: true });
        }, AUTO_REFRESH_MS);

        document.addEventListener("visibilitychange", () => {
            if (!document.hidden && !state.sending && state.messages.length > 0) {
                loadMessages({ silent: true });
            }
        });
    }

    function init() {
        updateCharCount();
        renderFeed();
        bindEvents();
        loadMessages();
    }

    init();
})();
