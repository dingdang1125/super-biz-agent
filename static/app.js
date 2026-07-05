// SuperBizAgent 前端 — 与 Java 版行为一致
class SuperBizAgentApp {
    constructor() {
        this.apiBaseUrl = 'http://localhost:9901/api';
        this.currentMode = 'stream';
        this.sessionId = this.generateSessionId();
        this.isStreaming = false;
        this.currentChatHistory = [];
        this.chatHistories = this.loadChatHistories();
        this.isCurrentChatFromHistory = false;

        this.initializeElements();
        this.bindEvents();
        this.updateUI();
        this.initMarkdown();
        this.checkAndSetCentered();
        this.renderChatHistory();
    }

    // ========== Markdown ==========
    initMarkdown() {
        const check = () => {
            if (typeof marked !== 'undefined') {
                marked.setOptions({ breaks: true, gfm: true, headerIds: false, mangle: false });
                if (typeof hljs !== 'undefined') {
                    marked.setOptions({ highlight: (code, lang) => {
                        if (lang && hljs.getLanguage(lang)) { try { return hljs.highlight(code, { language: lang }).value; } catch (e) {} }
                        return code;
                    }});
                }
            } else { setTimeout(check, 100); }
        };
        check();
    }
    renderMarkdown(c) { if (!c) return ''; try { return typeof marked!=='undefined' ? marked.parse(c) : this.escapeHtml(c); } catch(e) { return this.escapeHtml(c); } }
    highlightCodeBlocks(el) { if (typeof hljs!=='undefined' && el) el.querySelectorAll('pre code').forEach(b => { if (!b.classList.contains('hljs')) hljs.highlightElement(b); }); }

    // ========== DOM Elements ==========
    initializeElements() {
        this.newChatBtn = document.getElementById('newChatBtn');
        this.aiOpsSidebarBtn = document.getElementById('aiOpsSidebarBtn');
        this.messageInput = document.getElementById('messageInput');
        this.sendButton = document.getElementById('sendButton');
        this.toolsBtn = document.getElementById('toolsBtn');
        this.toolsMenu = document.getElementById('toolsMenu');
        this.uploadFileItem = document.getElementById('uploadFileItem');
        this.modeSelectorBtn = document.getElementById('modeSelectorBtn');
        this.modeDropdown = document.getElementById('modeDropdown');
        this.currentModeText = document.getElementById('currentModeText');
        this.fileInput = document.getElementById('fileInput');
        this.chatMessages = document.getElementById('chatMessages');
        this.loadingOverlay = document.getElementById('loadingOverlay');
        this.chatContainer = document.getElementById('chatContainer');
        this.welcomeGreeting = document.getElementById('welcomeGreeting');
        this.chatHistoryList = document.getElementById('chatHistoryList');
        this.checkAndSetCentered();
    }

    // ========== Event Bindings ==========
    bindEvents() {
        this.newChatBtn && this.newChatBtn.addEventListener('click', () => this.newChat());
        this.aiOpsSidebarBtn && this.aiOpsSidebarBtn.addEventListener('click', () => this.triggerAIOps());
        this.sendButton && this.sendButton.addEventListener('click', () => this.sendMessage());
        this.messageInput && this.messageInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); this.sendMessage(); }
        });
        this.toolsBtn && this.toolsBtn.addEventListener('click', (e) => { e.stopPropagation(); this.toggleToolsMenu(); });
        this.uploadFileItem && this.uploadFileItem.addEventListener('click', () => {
            this.showNotification('文件上传功能暂未开放', 'warning'); this.closeToolsMenu();
        });
        document.addEventListener('click', (e) => {
            if (this.toolsBtn && this.toolsMenu && !this.toolsBtn.contains(e.target) && !this.toolsMenu.contains(e.target)) this.closeToolsMenu();
            if (this.modeSelectorBtn && this.modeDropdown && !this.modeSelectorBtn.contains(e.target) && !this.modeDropdown.contains(e.target)) this.closeModeDropdown();
        });
        this.modeSelectorBtn && this.modeSelectorBtn.addEventListener('click', (e) => { e.stopPropagation(); this.toggleModeDropdown(); });
        document.querySelectorAll('.dropdown-item').forEach(item => {
            item.addEventListener('click', () => { this.selectMode(item.getAttribute('data-mode')); this.closeModeDropdown(); });
        });
    }
    toggleToolsMenu() { this.toolsBtn && this.toolsBtn.closest('.tools-btn-wrapper').classList.toggle('active'); }
    closeToolsMenu() { this.toolsBtn && this.toolsBtn.closest('.tools-btn-wrapper').classList.remove('active'); }
    toggleModeDropdown() { this.modeSelectorBtn && this.modeSelectorBtn.closest('.mode-selector-wrapper').classList.toggle('active'); }
    closeModeDropdown() { this.modeSelectorBtn && this.modeSelectorBtn.closest('.mode-selector-wrapper').classList.remove('active'); }
    selectMode(mode) { if (!this.isStreaming) { this.currentMode = mode; this.updateUI(); } }

    // ========== New Chat ==========
    newChat() {
        if (this.isStreaming) { this.showNotification('请等待当前对话完成后再新建对话', 'warning'); return; }
        if (this.currentChatHistory.length > 0) { this.isCurrentChatFromHistory ? this.updateCurrentChatHistory() : this.saveCurrentChat(); }
        this.isStreaming = false;
        this.messageInput && (this.messageInput.value = '');
        this.currentChatHistory = [];
        this.isCurrentChatFromHistory = false;
        this.chatMessages && (this.chatMessages.innerHTML = '');
        this.sessionId = this.generateSessionId();
        this.currentMode = 'stream';
        this.updateUI();
        this.checkAndSetCentered();
        this.chatContainer && (this.chatContainer.style.transition = 'all 0.5s ease');
        this.renderChatHistory();
    }

    // ========== Send Message ==========
    async sendMessage() {
        const message = this.messageInput ? this.messageInput.value.trim() : '';
        if (!message) { this.showNotification('请输入消息内容', 'warning'); return; }
        if (this.isStreaming) { this.showNotification('请等待当前对话完成', 'warning'); return; }

        this.addMessage('user', message);
        this.messageInput && (this.messageInput.value = '');
        this.isStreaming = true;
        this.updateUI();

        try {
            if (this.currentMode === 'quick') await this.sendQuickMessage(message);
            else await this.sendStreamMessage(message);
        } catch (error) {
            this.addMessage('assistant', '抱歉，发送消息时出现错误：' + error.message);
        } finally {
            this.isStreaming = false;
            this.updateUI();
            if (this.isCurrentChatFromHistory && this.currentChatHistory.length > 0) { this.updateCurrentChatHistory(); this.renderChatHistory(); }
        }
    }

    // Quick mode: non-SSE JSON request
    async sendQuickMessage(message) {
        const loadingMsg = this.addLoadingMessage('正在思考...');
        try {
            const resp = await fetch(this.apiBaseUrl + '/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ question: message })
            });
            if (!resp.ok) throw new Error('HTTP ' + resp.status);
            const data = await resp.json();

            if (loadingMsg && loadingMsg.parentNode) loadingMsg.parentNode.removeChild(loadingMsg);

            if (data.success) {
                this.addMessage('assistant', data.answer || '（无回复内容）');
            } else {
                throw new Error(data.error || '请求失败');
            }
        } catch (error) {
            if (loadingMsg && loadingMsg.parentNode) loadingMsg.parentNode.removeChild(loadingMsg);
            throw error;
        }
    }

    // Stream mode: SSE
    async sendStreamMessage(message) {
        const assistantEl = this.addMessage('assistant', '', true);
        let fullResponse = '';

        const resp = await fetch(this.apiBaseUrl + '/chat_stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question: message })
        });
        if (!resp.ok) throw new Error('HTTP ' + resp.status);

        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        try {
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop() || '';

                for (const line of lines) {
                    if (!line.startsWith('data: ')) continue;
                    try {
                        const ev = JSON.parse(line.slice(6));
                        if (ev.type === 'text' || ev.type === 'content') {
                            fullResponse += (ev.data || '');
                            if (assistantEl) {
                                const mc = assistantEl.querySelector('.message-content');
                                mc && (mc.innerHTML = this.renderMarkdown(fullResponse));
                                this.highlightCodeBlocks(mc);
                                this.scrollToBottom();
                            }
                        } else if (ev.type === 'tool_call') {
                            this.addSystemMsg(ev.data);
                        } else if (ev.type === 'tool_result') {
                            this.addSystemMsg(ev.data);
                        } else if (ev.type === 'source') {
                            this.addSystemMsg(ev.data);
                        } else if (ev.type === 'done') {
                            // stream complete
                        } else if (ev.type === 'error') {
                            throw new Error(ev.data);
                        }
                    } catch (e) { if (e.message && !e.message.includes('JSON') && !e.message.includes('data: ')) throw e; }
                }
            }
        } finally { reader.releaseLock(); }

        // Finalize
        if (assistantEl) {
            assistantEl.classList.remove('streaming');
            const mc = assistantEl.querySelector('.message-content');
            if (mc) { mc.innerHTML = this.renderMarkdown(fullResponse); this.highlightCodeBlocks(mc); }
        }
        if (fullResponse) {
            this.currentChatHistory.push({ type: 'assistant', content: fullResponse, timestamp: new Date().toISOString() });
            if (this.isCurrentChatFromHistory) { this.updateCurrentChatHistory(); this.renderChatHistory(); }
        }
    }

    // ========== AIOps ==========
    async triggerAIOps() {
        if (this.isStreaming) { this.showNotification('请等待当前操作完成', 'warning'); return; }
        this.newChat();
        this.showLoadingOverlay(true);
        const loadingMsg = this.addLoadingMessage('分析中...');
        this.isStreaming = true;
        this.updateUI();

        try {
            await this.sendAIOpsRequest(loadingMsg);
        } catch (error) {
            if (loadingMsg && loadingMsg.parentNode) {
                const mc = loadingMsg.querySelector('.message-content');
                mc && (mc.textContent = '抱歉，智能运维分析时出现错误：' + error.message);
            }
        } finally {
            this.isStreaming = false;
            this.showLoadingOverlay(false);
            this.updateUI();
        }
    }

    async sendAIOpsRequest(loadingMsg) {
        let finalReport = '';

        const resp = await fetch(this.apiBaseUrl + '/ai_ops', { method: 'POST' });
        if (!resp.ok) throw new Error('HTTP ' + resp.status);

        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        try {
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop() || '';

                for (const line of lines) {
                    if (!line.startsWith('data: ')) continue;
                    try {
                        const ev = JSON.parse(line.slice(6));
                        if (ev.type === 'report') {
                            finalReport = ev.data;
                            if (loadingMsg && loadingMsg.parentNode) loadingMsg.parentNode.removeChild(loadingMsg);
                            this.showLoadingOverlay(false);
                            this.addMessage('assistant', finalReport);
                        } else if (ev.type === 'planner') {
                            this.addSystemMsg('📋 ' + ev.data);
                        } else if (ev.type === 'executor') {
                            this.addSystemMsg('🔧 ' + ev.data);
                        } else if (ev.type === 'content') {
                            this.addSystemMsg(ev.data);
                        } else if (ev.type === 'done') {
                            // complete
                        } else if (ev.type === 'error') {
                            this.addSystemMsg('❌ ' + ev.data);
                        }
                    } catch (e) { if (e.message && !e.message.includes('JSON')) throw e; }
                }
            }
        } finally { reader.releaseLock(); }
    }

    // ========== Messages ==========
    addMessage(type, content, isStreaming, saveToHistory) {
        if (saveToHistory === undefined) saveToHistory = true;
        const isFirst = this.chatMessages && this.chatMessages.querySelectorAll('.message').length === 0;

        if (!isStreaming && saveToHistory && content) {
            this.currentChatHistory.push({ type, content, timestamp: new Date().toISOString() });
        }

        const div = this._renderMsgDOM({ type, content }, isStreaming);
        if (isFirst && this.chatContainer) { this.chatContainer.classList.remove('centered'); this.chatContainer.style.transition = 'all 0.5s ease'; }
        this.scrollToBottom();
        return div;
    }

    addSystemMsg(text) {
        const div = this._renderMsgDOM({ type: 'system', content: text }, false);
        this.scrollToBottom();
        return div;
    }

    _renderMsgDOM(m, isStreaming) {
        const msgDiv = document.createElement('div');
        const cssType = m.type === 'user' ? 'user' : 'assistant';
        msgDiv.className = 'message ' + cssType + (isStreaming ? ' streaming' : '');

        if (cssType !== 'user') {
            const av = document.createElement('div');
            av.className = 'message-avatar';
            av.innerHTML = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M12 2L15.09 8.26L22 9.27L17 14.14L18.18 21.02L12 17.77L5.82 21.02L7 14.14L2 9.27L8.91 8.26L12 2Z" fill="white"/></svg>';
            msgDiv.appendChild(av);
        }

        const wrap = document.createElement('div');
        wrap.className = 'message-content-wrapper';
        const mc = document.createElement('div');
        mc.className = 'message-content';

        if (m.type === 'system') {
            mc.style.cssText = 'font-size:12px;color:#5f6368;background:#f8f9fa;border-left:3px solid #1a73e8;padding:8px 12px;border-radius:6px;margin:2px 0;';
            mc.textContent = m.content;
        } else if (m.type === 'assistant' && !isStreaming) {
            mc.innerHTML = this.renderMarkdown(m.content);
            this.highlightCodeBlocks(mc);
        } else if (m.type === 'assistant' && isStreaming) {
            mc.textContent = '';
        } else {
            mc.textContent = m.content;
        }

        wrap.appendChild(mc); msgDiv.appendChild(wrap);
        this.chatMessages && this.chatMessages.appendChild(msgDiv);
        return msgDiv;
    }

    addLoadingMessage(content) {
        const div = document.createElement('div');
        div.className = 'message assistant';
        const av = document.createElement('div');
        av.className = 'message-avatar';
        av.innerHTML = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M12 2L15.09 8.26L22 9.27L17 14.14L18.18 21.02L12 17.77L5.82 21.02L7 14.14L2 9.27L8.91 8.26L12 2Z" fill="white"/></svg>';
        div.appendChild(av);

        const wrap = document.createElement('div');
        wrap.className = 'message-content-wrapper';
        const mc = document.createElement('div');
        mc.className = 'message-content loading-message-content';
        const s = document.createElement('span'); s.textContent = content;
        const icon = document.createElement('span');
        icon.className = 'loading-spinner-icon';
        icon.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8z" fill="currentColor" opacity="0.2"/><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10c1.54 0 3-.36 4.28-1l-1.5-2.6C13.64 19.62 12.84 20 12 20c-4.41 0-8-3.59-8-8s3.59-8 8-8c.84 0 1.64.38 2.18 1l1.5-2.6C13 2.36 12.54 2 12 2z" fill="currentColor"/></svg>';
        mc.appendChild(s); mc.appendChild(icon);
        wrap.appendChild(mc); div.appendChild(wrap);
        this.chatMessages && this.chatMessages.appendChild(div);
        const isFirst = this.chatMessages && this.chatMessages.querySelectorAll('.message').length === 1;
        if (isFirst && this.chatContainer) { this.chatContainer.classList.remove('centered'); this.chatContainer.style.transition = 'all 0.5s ease'; }
        this.scrollToBottom();
        return div;
    }

    // ========== History (localStorage) ==========
    loadChatHistories() { try { return JSON.parse(localStorage.getItem('chatHistories') || '[]'); } catch(e) { return []; } }
    saveChatHistories() { try { localStorage.setItem('chatHistories', JSON.stringify(this.chatHistories)); } catch(e) {} }
    saveCurrentChat() {
        if (this.currentChatHistory.length === 0) return;
        const idx = this.chatHistories.findIndex(h => h.id === this.sessionId);
        if (idx !== -1) { this.updateCurrentChatHistory(); return; }
        const first = this.currentChatHistory.find(m => m.type === 'user');
        const title = first ? first.content.substring(0, 30) + (first.content.length > 30 ? '...' : '') : '新对话';
        this.chatHistories.unshift({ id: this.sessionId, title, messages: [...this.currentChatHistory], createdAt: new Date().toISOString(), updatedAt: new Date().toISOString() });
        if (this.chatHistories.length > 50) this.chatHistories = this.chatHistories.slice(0, 50);
        this.saveChatHistories();
    }
    updateCurrentChatHistory() {
        if (this.currentChatHistory.length === 0) return;
        const idx = this.chatHistories.findIndex(h => h.id === this.sessionId);
        if (idx === -1) { this.saveCurrentChat(); return; }
        const h = this.chatHistories[idx];
        h.messages = [...this.currentChatHistory];
        h.updatedAt = new Date().toISOString();
        const first = this.currentChatHistory.find(m => m.type === 'user');
        if (first) h.title = first.content.substring(0, 30) + (first.content.length > 30 ? '...' : '');
        this.saveChatHistories();
    }
    renderChatHistory() {
        if (!this.chatHistoryList) return;
        this.chatHistoryList.innerHTML = '';
        if (this.chatHistories.length === 0) return;
        this.chatHistories.forEach((h) => {
            const item = document.createElement('div');
            item.className = 'history-item';
            item.innerHTML = '<div class="history-item-content"><span class="history-item-title">' + this.escapeHtml(h.title) + '</span></div>'
                + '<button class="history-item-delete"><svg viewBox="0 0 24 24" fill="none"><path d="M18 6L6 18M6 6L18 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>';
            item.addEventListener('click', (e) => { if (!e.target.closest('.history-item-delete')) this.loadChatHistory(h.id); });
            item.querySelector('.history-item-delete').addEventListener('click', (e) => { e.stopPropagation(); this.deleteChatHistory(h.id); });
            this.chatHistoryList.appendChild(item);
        });
    }
    loadChatHistory(id) {
        const h = this.chatHistories.find(x => x.id === id);
        if (!h) return;
        if (this.currentChatHistory.length > 0 && this.sessionId !== id) { this.isCurrentChatFromHistory ? this.updateCurrentChatHistory() : this.saveCurrentChat(); }
        this.sessionId = h.id;
        this.currentChatHistory = [...h.messages];
        this.isCurrentChatFromHistory = true;
        this.chatMessages && (this.chatMessages.innerHTML = '');
        h.messages.forEach(m => this.addMessage(m.type, m.content, false, false));
        this.checkAndSetCentered();
        this.renderChatHistory();
    }
    deleteChatHistory(id) {
        this.chatHistories = this.chatHistories.filter(h => h.id !== id);
        this.saveChatHistories();
        this.renderChatHistory();
        if (this.sessionId === id) { this.currentChatHistory = []; this.chatMessages && (this.chatMessages.innerHTML = ''); this.sessionId = this.generateSessionId(); this.checkAndSetCentered(); }
    }

    // ========== UI Helpers ==========
    updateUI() {
        if (this.currentModeText) this.currentModeText.textContent = this.currentMode === 'quick' ? '快速' : '流式';
        document.querySelectorAll('.dropdown-item').forEach(item => { item.classList.toggle('active', item.getAttribute('data-mode') === this.currentMode); });
        if (this.sendButton) this.sendButton.disabled = this.isStreaming;
        if (this.messageInput) this.messageInput.disabled = this.isStreaming;
    }
    checkAndSetCentered() {
        if (this.chatMessages && this.chatContainer) {
            const has = this.chatMessages.querySelectorAll('.message').length > 0;
            has ? this.chatContainer.classList.remove('centered') : this.chatContainer.classList.add('centered');
        }
    }
    scrollToBottom() { this.chatMessages && (this.chatMessages.scrollTop = this.chatMessages.scrollHeight); }
    showLoadingOverlay(show) {
        if (!this.loadingOverlay) return;
        this.loadingOverlay.style.display = show ? 'flex' : 'none';
        document.body.style.overflow = show ? 'hidden' : '';
    }
    showNotification(message, type) {
        type = type || 'info';
        const n = document.createElement('div');
        n.className = 'notification';
        n.textContent = message;
        n.style.cssText = 'position:fixed;top:20px;right:20px;padding:15px 20px;border-radius:8px;color:white;font-weight:500;z-index:10000;animation:slideIn 0.3s ease;max-width:300px;';
        const colors = { info: '#1a73e8', success: '#34a853', warning: '#fbbc04', error: '#ea4335' };
        n.style.backgroundColor = colors[type] || colors.info;
        document.body.appendChild(n);
        setTimeout(() => { n.style.animation = 'slideOut 0.3s ease'; setTimeout(() => { if (n.parentNode) n.parentNode.removeChild(n); }, 300); }, 3000);
    }
    escapeHtml(text) { const d = document.createElement('div'); d.textContent = text; return d.innerHTML; }
    generateSessionId() { return 'session_' + Math.random().toString(36).substr(2, 9) + '_' + Date.now(); }
}

// Add CSS animations
const s = document.createElement('style');
s.textContent = '@keyframes slideIn{from{transform:translateX(100%);opacity:0}to{transform:translateX(0);opacity:1}}@keyframes slideOut{from{transform:translateX(0);opacity:1}to{transform:translateX(100%);opacity:0}}';
document.head.appendChild(s);

document.addEventListener('DOMContentLoaded', () => { new SuperBizAgentApp(); });
