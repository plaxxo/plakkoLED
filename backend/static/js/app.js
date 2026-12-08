const APP_CONFIG = {

    apiBaseUrl: '/api/v1',

    debounce: {
        search: 500,
        resize: 250,
    },

    animation: {
        fast: 150,
        normal: 300,
        slow: 500,
    },

    storage: {
        theme: 'plakkoledx-theme',
        lastScan: 'plakkoledx-last-scan',
    },
};


document.addEventListener('DOMContentLoaded', () => {

    htmx.config.globalViewTransitions = true;

    htmx.config.defaultSwapStyle = 'innerHTML';

    htmx.config.timeout = 30000;

    document.body.addEventListener('htmx:beforeRequest', (evt) => {

        document.body.classList.add('htmx-request');

        const event = new CustomEvent('htmx-loading', { detail: { request: evt.detail } });
        document.dispatchEvent(event);
    });

    document.body.addEventListener('htmx:afterRequest', (evt) => {

        document.body.classList.remove('htmx-request');

        const event = new CustomEvent('htmx-loaded', { detail: { response: evt.detail } });
        document.dispatchEvent(event);
    });

    document.body.addEventListener('htmx:responseError', (evt) => {
        console.error('HTMX Error:', {
            status: evt.detail.xhr.status,
            statusText: evt.detail.xhr.statusText,
            path: evt.detail.requestConfig.path,
        });

        showNotification({
            type: 'error',
            title: 'Fehler',
            message: `Anfrage fehlgeschlagen: ${evt.detail.xhr.status} ${evt.detail.xhr.statusText}`,
        });
    });

    document.body.addEventListener('htmx:beforeSwap', (evt) => {

        if (evt.detail.elt && evt.detail.elt.classList) {
            evt.detail.elt.classList.add('animate-fade-out');
        }
    });

    document.body.addEventListener('htmx:afterSettle', (evt) => {

        if (evt.detail.elt && evt.detail.elt.classList) {
            evt.detail.elt.classList.remove('animate-fade-out');
            evt.detail.elt.classList.add('animate-fade-in');
        }

        dismissNotifications();
    });
});


function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}


function throttle(func, limit) {
    let inThrottle;
    return function executedFunction(...args) {
        if (!inThrottle) {
            func(...args);
            inThrottle = true;
            setTimeout(() => { inThrottle = false; }, limit);
        }
    };
}


function formatDate(date, format = 'YYYY-MM-DD HH:mm:ss') {
    if (!date) return '-';

    const d = new Date(date);
    if (isNaN(d.getTime())) return '-';

    const options = {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
    };

    return d.toLocaleDateString('de-DE', options);
}


function formatNumber(num, decimals = 0) {
    if (num === null || num === undefined) return '-';
    return num.toLocaleString('de-DE', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
    });
}


function generateId(prefix = 'id') {
    return `${prefix}-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
}


async function copyToClipboard(text) {
    try {
        await navigator.clipboard.writeText(text);
        return true;
    } catch (error) {

        const textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        const success = document.execCommand('copy');
        document.body.removeChild(textarea);
        return success;
    }
}


function getUrlParam(name) {
    const params = new URLSearchParams(window.location.search);
    return params.get(name);
}


function setUrlParam(name, value) {
    const url = new URL(window.location);
    const params = new URLSearchParams(url.search);
    params.set(name, value);
    url.search = params.toString();
    window.history.pushState({}, '', url);
}


function removeUrlParam(name) {
    const url = new URL(window.location);
    const params = new URLSearchParams(url.search);
    params.delete(name);
    url.search = params.toString();
    window.history.pushState({}, '', url);
}


function isInViewport(element) {
    const rect = element.getBoundingClientRect();
    return (
        rect.top >= 0 &&
        rect.left >= 0 &&
        rect.bottom <= (window.innerHeight || document.documentElement.clientHeight) &&
        rect.right <= (window.innerWidth || document.documentElement.clientWidth)
    );
}


function scrollToElement(element, offset = 0, behavior = 'smooth') {
    const rect = element.getBoundingClientRect();
    const top = rect.top + window.pageYOffset - offset;
    window.scrollTo({
        top,
        behavior,
    });
}


function showNotification(typeOrOptions, messageArg, timeoutArg) {
    if (typeof typeOrOptions === 'object' && typeOrOptions !== null) {
        const { type = 'info', message = '', duration } = typeOrOptions;
        return showNotification(type, message, duration);
    }

    const type = typeOrOptions || 'info';
    const id = generateId('notification');
    const timeout = typeof timeoutArg === 'number' ? timeoutArg : 5000;

    if (typeof window.showNotificationToast === 'function') {
        return window.showNotificationToast(type, messageArg, timeout);
    }

    const area = document.getElementById('notification-area');
    if (!area) return null;

    const toast = document.createElement('div');
    toast.id = id;
    toast.setAttribute('role', 'status');
    toast.className = `alert rounded-field border text-sm shadow-sm alert-${type}`;
    toast.textContent = messageArg || '';
    area.appendChild(toast);
    setTimeout(() => toast.remove(), timeout);
    return id;
}


function dismissNotifications() {
    const area = document.getElementById('notification-area');
    if (area) {
        area.innerHTML = '';
    }
}


function initTheme() {
    const storedTheme = localStorage.getItem(APP_CONFIG.storage.theme);
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;

    let theme = storedTheme || (prefersDark ? 'dark' : 'light');

    applyTheme(theme);

    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
        if (!storedTheme) {
            applyTheme(e.matches ? 'dark' : 'light');
        }
    });
}


function applyTheme(theme) {
    const html = document.documentElement;

    html.classList.remove('light', 'dark');

    html.classList.add(theme);

    localStorage.setItem(APP_CONFIG.storage.theme, theme);

    const toggle = document.getElementById('theme-toggle');
    if (toggle) {
        updateThemeToggle(theme);
    }
}


function toggleTheme() {
    const currentTheme = document.documentElement.classList.contains('dark') ? 'dark' : 'light';
    const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
    applyTheme(newTheme);
}


function updateThemeToggle(theme) {
    const toggle = document.getElementById('theme-toggle');
    if (!toggle) return;

    const icon = toggle.querySelector('svg');
    if (!icon) return;

    if (theme === 'dark') {
        icon.innerHTML = `
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                  d="M12 3v1m0 16v1m9-9h-1M4 12H3m15.364 6.364l-.707-.707M6.343 6.343l-.707-.707m12.728 0l-.707.707M6.343 17.657l-.707.707M16 12a4 4 0 11-8 0 4 4 0 018 0z"></path>
        `;
    } else {
        icon.innerHTML = `
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                  d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"></path>
        `;
    }
}


class WebSocketClient {
    constructor(url) {
        this.url = url;
        this.socket = null;
        this.handlers = {};
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 5;
        this.reconnectDelay = 1000;
    }

    connect() {
        this.socket = new WebSocket(this.url);

        this.socket.onopen = () => {
            this.reconnectAttempts = 0;
            console.log('WebSocket connected');
            this.handleEvent('connect');
        };

        this.socket.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                this.handleEvent('message', data);
            } catch (error) {
                console.error('Error parsing WebSocket message:', error);
            }
        };

        this.socket.onclose = () => {
            console.log('WebSocket disconnected');
            this.handleEvent('disconnect');

            if (this.reconnectAttempts < this.maxReconnectAttempts) {
                this.reconnectAttempts++;
                setTimeout(() => {
                    this.connect();
                }, this.reconnectDelay * this.reconnectAttempts);
            }
        };

        this.socket.onerror = (error) => {
            console.error('WebSocket error:', error);
            this.handleEvent('error', error);
        };
    }

    on(event, handler) {
        if (!this.handlers[event]) {
            this.handlers[event] = [];
        }
        this.handlers[event].push(handler);
    }

    off(event, handler) {
        if (this.handlers[event]) {
            this.handlers[event] = this.handlers[event].filter(h => h !== handler);
        }
    }

    handleEvent(event, data) {
        if (this.handlers[event]) {
            this.handlers[event].forEach(handler => {
                handler(data);
            });
        }
    }

    send(data) {
        if (this.socket && this.socket.readyState === WebSocket.OPEN) {
            this.socket.send(JSON.stringify(data));
        }
    }

    close() {
        if (this.socket) {
            this.socket.close();
            this.socket = null;
        }
    }
}


async function triggerDiscoveryScan() {
    try {
        const response = await fetch('/api/v1/discovery/scan', {
            method: 'POST',
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();
        return data;
    } catch (error) {
        console.error('Discovery scan failed:', error);
        showNotification({
            type: 'error',
            title: 'Discovery-Fehler',
            message: 'Gerätescan fehlgeschlagen',
        });
        return null;
    }
}


async function getDiscoveryStats() {
    try {
        const response = await fetch('/api/v1/discovery/stats');

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();
        return data.statistics || data;
    } catch (error) {
        console.error('Failed to get discovery stats:', error);
        return null;
    }
}


async function updateDiscoveryStatus() {
    const stats = await getDiscoveryStats();

    if (stats) {

        const totalDevicesEl = document.getElementById('total-devices');
        if (totalDevicesEl) {
            totalDevicesEl.textContent = stats.total_devices || 0;
        }

        const onlineDevicesEl = document.getElementById('online-devices');
        if (onlineDevicesEl) {
            onlineDevicesEl.textContent = stats.online_devices || 0;
        }

        const discoveryStatusEl = document.getElementById('discovery-status');
        if (discoveryStatusEl) {
            const status = stats.is_running ? 'Aktiv' : 'Inaktiv';
            const color = stats.is_running ? 'text-green-600' : 'text-red-600';
            discoveryStatusEl.innerHTML = `
                <span class="inline-block w-2 h-2 rounded-full ${stats.is_running ? 'bg-green-500' : 'bg-red-500'} mr-2"></span>
                <span class="${color}">${status}</span>
            `;
        }
    }
}


async function setDeviceState(deviceId, state) {
    try {
        const params = new URLSearchParams(state);
        const response = await fetch(`/api/v1/devices/${deviceId}/state?${params.toString()}`, {
            method: 'POST',
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        return await response.json();
    } catch (error) {
        console.error('Failed to set device state:', error);
        showNotification({
            type: 'error',
            title: 'Steuerungsfehler',
            message: 'Gerätesteuerung fehlgeschlagen',
        });
        return null;
    }
}


async function toggleDevice(deviceId) {
    try {
        const response = await fetch(`/api/v1/devices/${deviceId}/toggle`, {
            method: 'POST',
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        return await response.json();
    } catch (error) {
        console.error('Failed to toggle device:', error);
        showNotification({
            type: 'error',
            title: 'Toggle-Fehler',
            message: 'Gerät konnte nicht umgeschaltet werden',
        });
        return null;
    }
}


async function getDeviceState(deviceId) {
    try {
        const response = await fetch(`/api/v1/devices/${deviceId}/state`);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        return await response.json();
    } catch (error) {
        console.error('Failed to get device state:', error);
        return null;
    }
}


async function setGroupState(groupId, state) {
    try {
        const params = new URLSearchParams(state);
        const response = await fetch(`/api/v1/groups/${groupId}/state?${params.toString()}`, {
            method: 'POST',
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        return await response.json();
    } catch (error) {
        console.error('Failed to set group state:', error);
        showNotification({
            type: 'error',
            title: 'Gruppensteuerungsfehler',
            message: 'Gruppensteuerung fehlgeschlagen',
        });
        return null;
    }
}


async function getGroupDevices(groupId) {
    try {
        const response = await fetch(`/api/v1/groups/${groupId}/devices`);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        return await response.json();
    } catch (error) {
        console.error('Failed to get group devices:', error);
        return null;
    }
}


document.addEventListener('DOMContentLoaded', () => {

    initTheme();

    updateDiscoveryStatus();
    setInterval(updateDiscoveryStatus, 30000);

    document.querySelectorAll('[data-tooltip]').forEach(el => {
        el.addEventListener('mouseenter', () => {

        });
    });

    console.log('%c plakkoLEDx ', 'background: #0e7490; color: #ffffff; font-size: 16px; padding: 5px;');
    console.log('%c WLED-Server ', 'background: #374151; color: #ffffff; font-size: 12px; padding: 3px;');
});


window.plakkoLEDx = {
    showNotification,
    dismissNotifications,
    toggleTheme,
    initTheme,
    applyTheme,
    triggerDiscoveryScan,
    getDiscoveryStats,
    updateDiscoveryStatus,
    setDeviceState,
    toggleDevice,
    getDeviceState,
    setGroupState,
    getGroupDevices,
};
