// TV Queue Display — Alpine.js component
// Auto-refresh via SSE, fullscreen display

function tvQueue(companyId, initialQueue) {
    return {
        companyId,
        queue: initialQueue || [],
        currentTime: '',
        eventSource: null,

        init() {
            this.updateTime();
            setInterval(() => this.updateTime(), 1000);
            this.connectSSE();
        },

        connectSSE() {
            this.eventSource = new EventSource(`/api/v1/queue/stream`);
            this.eventSource.onmessage = (e) => {
                try {
                    const data = JSON.parse(e.data);
                    if (data.queue) this.queue = data.queue;
                } catch {}
            };
            this.eventSource.onerror = () => {
                this.eventSource.close();
                setTimeout(() => this.connectSSE(), 5000);
            };
        },

        updateTime() {
            const now = new Date();
            this.currentTime = now.toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' });
        },

        get inProgress() {
            return this.queue.filter(a => a.state === 'in_progress');
        },

        get waiting() {
            return this.queue.filter(a => a.state === 'waiting').slice(0, 10);
        },
    };
}
