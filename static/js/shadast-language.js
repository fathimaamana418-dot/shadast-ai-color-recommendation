/*
 * Shadast interface language support.
 * Uses MyMemory's public translation endpoint for interface text, caches results
 * in the visitor's browser, and leaves the original text in place when a
 * translation is unavailable.
 */
(() => {
    "use strict";

    const LANGUAGE_KEY = "shadast_language_v1";
    const CACHE_KEY = "shadast_translation_cache_v1";
    const SUPPORTED = new Set([
        "en", "si", "ta", "hi", "ar", "bn", "ur", "zh-CN", "ja", "ko",
        "fr", "es", "de", "it", "pt", "ru", "nl", "tr", "id", "ms",
        "th", "vi", "pl", "sv", "el"
    ]);
    const RTL_LANGUAGES = new Set(["ar", "ur"]);
    const SKIP_SELECTOR = [
        "script", "style", "noscript", "code", "pre", "svg", "textarea",
        "input", "select", "option", "[contenteditable='true']", "[data-no-translate]",
        "#headerProfileName", "#accountDropdownName", "#accountDropdownEmail",
        ".header-profile-name", ".account-dropdown-info strong", ".account-dropdown-info small",
        ".account-summary h3", ".avatar", ".account-avatar", ".profile-name", ".profile-email",
        ".palette-name", ".palette-title", ".palette-hex", ".palette-colour-name",
        ".palette-color-name", ".user-content", ".user-generated"
    ].join(",");
    const ATTRIBUTES = ["placeholder", "title", "aria-label", "alt"];
    const SKIP_ATTRIBUTE_SELECTOR = "script, style, noscript, code, pre, svg, [data-no-translate]";

    const sourceText = new WeakMap();
    const renderedText = new WeakMap();
    const sourceAttributes = new WeakMap();
    const renderedAttributes = new WeakMap();
    const knownTextNodes = new Set();
    const knownElements = new Set();
    const pendingNodes = new Set();
    const pendingAttributes = new Set();
    const expectedMutations = new WeakSet();

    let activeLanguage = "en";
    let languageRun = 0;
    let working = false;
    let cache = {};
    let cacheLoaded = false;
    let mutationTimer = null;

    function readCache() {
        if (cacheLoaded) return;
        cacheLoaded = true;
        try {
            const saved = localStorage.getItem(CACHE_KEY);
            cache = saved ? JSON.parse(saved) : {};
            if (!cache || typeof cache !== "object") cache = {};
        } catch (_) {
            cache = {};
        }
    }

    function writeCache() {
        try {
            const entries = Object.entries(cache);
            if (entries.length > 2500) {
                cache = Object.fromEntries(entries.slice(-2000));
            }
            localStorage.setItem(CACHE_KEY, JSON.stringify(cache));
        } catch (error) {
            console.warn("Shadast translation cache could not be saved.", error);
        }
    }

    function decodeEntities(value) {
        const holder = document.createElement("textarea");
        holder.innerHTML = value;
        return holder.value;
    }

    function byteLength(value) {
        return new TextEncoder().encode(value).length;
    }

    function splitLongText(value, maxBytes = 430) {
        const words = value.split(/(\s+)/);
        const chunks = [];
        let current = "";
        for (const word of words) {
            if (current && byteLength(current + word) > maxBytes) {
                chunks.push(current);
                current = "";
            }
            if (byteLength(word) > maxBytes) {
                if (current) chunks.push(current);
                chunks.push(word.slice(0, maxBytes));
                current = "";
            } else {
                current += word;
            }
        }
        if (current) chunks.push(current);
        return chunks;
    }

    async function requestTranslation(text, language) {
        const key = `${language}\u0000${text}`;
        readCache();
        if (Object.prototype.hasOwnProperty.call(cache, key)) return cache[key];

        const params = new URLSearchParams({
            q: text,
            langpair: `en|${language}`,
            mt: "1"
        });
        const response = await fetch(`https://api.mymemory.translated.net/get?${params.toString()}`, {
            method: "GET",
            headers: { "Accept": "application/json" },
            mode: "cors",
            cache: "force-cache"
        });
        if (!response.ok) throw new Error(`Translation service returned HTTP ${response.status}.`);

        const data = await response.json();
        if (Number(data.responseStatus) !== 200 || !data.responseData?.translatedText) {
            throw new Error(data.responseDetails || "Translation is not available for this phrase.");
        }

        const translated = decodeEntities(String(data.responseData.translatedText)).trim();
        const result = translated || text;
        cache[key] = result;
        return result;
    }

    async function translateText(text, language) {
        if (language === "en" || !text.trim()) return text;
        const chunks = splitLongText(text);
        const output = [];
        for (const chunk of chunks) {
            try {
                output.push(await requestTranslation(chunk, language));
            } catch (error) {
                console.warn("Shadast could not translate one text segment.", error);
                output.push(chunk);
            }
        }
        return output.join("");
    }

    async function runWithLimit(items, limit, callback) {
        let next = 0;
        const workers = Array.from({ length: Math.min(limit, items.length) }, async () => {
            while (next < items.length) {
                const index = next++;
                await callback(items[index]);
            }
        });
        await Promise.all(workers);
    }

    function isSkippableTextNode(node) {
        if (!node || node.nodeType !== Node.TEXT_NODE || !node.parentElement) return true;
        if (!node.data.trim() || !/[A-Za-z]/.test(node.data)) return true;
        if (node.parentElement.matches(".account-summary p") && node.data.includes("@")) return true;
        return Boolean(node.parentElement.closest(SKIP_SELECTOR));
    }

    function registerTextNode(node, force = false) {
        if (isSkippableTextNode(node)) return false;
        const previousRendered = renderedText.get(node);
        if (!sourceText.has(node)) {
            sourceText.set(node, node.data);
            knownTextNodes.add(node);
        } else if (force || (previousRendered !== undefined && node.data !== previousRendered)) {
            sourceText.set(node, node.data);
        }
        return true;
    }

    function walkTextNodes(root, callback) {
        if (!root) return;
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        let node;
        while ((node = walker.nextNode())) callback(node);
    }

    function registerElementAttributes(element) {
        if (!element || element.nodeType !== Node.ELEMENT_NODE || element.matches(SKIP_ATTRIBUTE_SELECTOR)) return;
        if (element.closest(".avatar, .account-avatar, .profile-photo, .profile-picture, [data-user-content]")) return;
        const values = ATTRIBUTES.filter(name => {
            const value = element.getAttribute(name);
            return value && /[A-Za-z]/.test(value);
        });
        if (!values.length) return;
        let originals = sourceAttributes.get(element);
        if (!originals) {
            originals = {};
            sourceAttributes.set(element, originals);
            knownElements.add(element);
        }
        values.forEach(name => {
            const current = element.getAttribute(name);
            const rendered = renderedAttributes.get(element)?.[name];
            if (!(name in originals) || (rendered !== undefined && current !== rendered)) {
                originals[name] = current;
            }
        });
    }

    function collectAttributes(root) {
        const elements = [];
        if (root.nodeType === Node.ELEMENT_NODE) elements.push(root);
        if (root.querySelectorAll) elements.push(...root.querySelectorAll("*"));
        elements.forEach(registerElementAttributes);
    }

    function collectPageContent() {
        walkTextNodes(document.head, node => registerTextNode(node));
        walkTextNodes(document.body, node => registerTextNode(node));
        collectAttributes(document.head);
        collectAttributes(document.body);
    }

    function restoreOriginalContent() {
        knownTextNodes.forEach(node => {
            if (!node.isConnected) return;
            const original = sourceText.get(node);
            if (typeof original === "string") {
                if (node.data !== original) {
                    expectedMutations.add(node);
                    node.data = original;
                }
                renderedText.set(node, original);
            }
        });
        knownElements.forEach(element => {
            if (!element.isConnected) return;
            const originals = sourceAttributes.get(element);
            if (!originals) return;
            Object.entries(originals).forEach(([name, value]) => {
                element.setAttribute(name, value);
                const rendered = renderedAttributes.get(element) || {};
                rendered[name] = value;
                renderedAttributes.set(element, rendered);
            });
        });
    }

    async function translateRegisteredContent(language, runId) {
        const textNodes = Array.from(knownTextNodes).filter(node => node.isConnected && registerTextNode(node));
        const attributes = [];
        knownElements.forEach(element => {
            if (!element.isConnected || element.matches(SKIP_ATTRIBUTE_SELECTOR)) return;
            const originals = sourceAttributes.get(element) || {};
            Object.entries(originals).forEach(([name, value]) => {
                if (value && /[A-Za-z]/.test(value)) attributes.push({ element, name, value });
            });
        });

        let completed = 0;
        const total = textNodes.length + attributes.length;
        await runWithLimit(textNodes, 3, async node => {
            const raw = sourceText.get(node);
            if (typeof raw !== "string" || !node.isConnected) return;
            const match = raw.match(/^(\s*)([\s\S]*?)(\s*)$/);
            if (!match || !match[2]) return;
            const translated = await translateText(match[2], language);
            if (activeLanguage !== language || runId !== languageRun || !node.isConnected) return;
            const result = match[1] + translated + match[3];
            if (node.data !== result) {
                expectedMutations.add(node);
                node.data = result;
            }
            renderedText.set(node, result);
            completed++;
        });

        await runWithLimit(attributes, 3, async item => {
            const translated = await translateText(item.value, language);
            if (activeLanguage !== language || runId !== languageRun || !item.element.isConnected) return;
            item.element.setAttribute(item.name, translated);
            const rendered = renderedAttributes.get(item.element) || {};
            rendered[item.name] = translated;
            renderedAttributes.set(item.element, rendered);
            completed++;
        });

        if (completed) writeCache();
        document.dispatchEvent(new CustomEvent("shadast:language-applied", {
            detail: { language, translated: completed, total }
        }));
    }

    async function setLanguage(language) {
        const selected = SUPPORTED.has(language) ? language : "en";
        const runId = ++languageRun;
        activeLanguage = selected;
        document.documentElement.lang = selected;
        document.documentElement.dir = RTL_LANGUAGES.has(selected) ? "rtl" : "ltr";

        try {
            localStorage.setItem(LANGUAGE_KEY, selected);
        } catch (error) {
            console.warn("Shadast could not store the language preference.", error);
        }

        collectPageContent();
        working = true;
        restoreOriginalContent();
        if (selected === "en") {
            if (runId === languageRun) working = false;
            document.dispatchEvent(new CustomEvent("shadast:language-applied", {
                detail: { language: selected, translated: 0, total: knownTextNodes.size }
            }));
            return;
        }
        try {
            await translateRegisteredContent(selected, runId);
        } finally {
            if (runId === languageRun) {
                working = false;
                if (pendingNodes.size || pendingAttributes.size) queueNewContent();
            }
        }
    }

    function queueNewContent() {
        if (working || activeLanguage === "en" || mutationTimer) return;
        mutationTimer = window.setTimeout(async () => {
            mutationTimer = null;
            if (working || activeLanguage === "en") return;
            const nodes = Array.from(pendingNodes);
            const elements = Array.from(pendingAttributes);
            pendingNodes.clear();
            pendingAttributes.clear();
            nodes.forEach(node => registerTextNode(node));
            elements.forEach(element => {
                if (element && element.isConnected) collectAttributes(element);
            });
            await translateRegisteredContent(activeLanguage, languageRun);
        }, 120);
    }

    const observer = new MutationObserver(records => {
        records.forEach(record => {
            if (record.type === "characterData") {
                const node = record.target;
                if (expectedMutations.has(node)) {
                    expectedMutations.delete(node);
                    return;
                }
                if (node.data !== renderedText.get(node)) {
                    registerTextNode(node, true);
                    pendingNodes.add(node);
                }
            } else if (record.type === "childList") {
                record.addedNodes.forEach(added => {
                    if (added.nodeType === Node.TEXT_NODE) {
                        pendingNodes.add(added);
                    } else if (added.nodeType === Node.ELEMENT_NODE) {
                        walkTextNodes(added, node => pendingNodes.add(node));
                        pendingAttributes.add(added);
                    }
                });
            } else if (record.type === "attributes") {
                const current = record.target.getAttribute(record.attributeName);
                const rendered = renderedAttributes.get(record.target)?.[record.attributeName];
                if (current !== rendered) pendingAttributes.add(record.target);
            }
        });
        queueNewContent();
    });

    function getInitialLanguage() {
        try {
            const saved = localStorage.getItem(LANGUAGE_KEY);
            if (SUPPORTED.has(saved)) return saved;
            const settings = JSON.parse(localStorage.getItem("shadast_settings_v1") || "null");
            if (settings && SUPPORTED.has(settings.language)) return settings.language;
        } catch (_) { /* Use the account setting below. */ }
        return "";
    }

    // Start observing before the first translation so generated text nodes can
    // be distinguished from application updates even during initial page load.
    observer.observe(document.body, {
        subtree: true,
        childList: true,
        characterData: true,
        attributes: true,
        attributeFilter: ATTRIBUTES
    });

    async function initialise() {
        let language = getInitialLanguage();
        if (!language) {
            try {
                const response = await fetch("/api/settings", {
                    credentials: "same-origin",
                    headers: { "Accept": "application/json" },
                    cache: "no-store"
                });
                if (response.ok) {
                    const settings = await response.json();
                    if (SUPPORTED.has(settings.language)) language = settings.language;
                }
            } catch (_) { /* English fallback is safe when the API is offline. */ }
        }
        await setLanguage(language || "en");
    }

    window.ShadastI18n = {
        setLanguage,
        getLanguage: () => activeLanguage,
        supportedLanguages: Array.from(SUPPORTED)
    };

    window.addEventListener("storage", event => {
        if (event.key === LANGUAGE_KEY && SUPPORTED.has(event.newValue)) {
            setLanguage(event.newValue);
        }
    });

    window.addEventListener("shadast:settings-updated", event => {
        const language = event.detail?.language;
        if (SUPPORTED.has(language) && language !== activeLanguage) setLanguage(language);
    });

    if ("BroadcastChannel" in window) {
        try {
            const channel = new BroadcastChannel("shadast-settings-sync");
            channel.addEventListener("message", event => {
                const language = event.data?.settings?.language;
                if (event.data?.type === "settings-updated" && SUPPORTED.has(language)) {
                    setLanguage(language);
                }
            });
        } catch (error) {
            console.warn("Shadast language sync channel is unavailable.", error);
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initialise, { once: true });
    } else {
        initialise();
    }
})();
