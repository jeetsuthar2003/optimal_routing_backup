class RouteLoader {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.messages = [
            "Calculating the fastest route...",
            "Searching for fuel stations along the way...",
            "Running optimization algorithm...",
            "Polishing your route for maximum savings..."
        ];
        this.fallbackMessages = [
            "Still crunching the numbers...",
            "Optimizing heavy corridor sectors...",
            "Wait...Our AI (Another Indian) is on it...", 
            "Connecting to NASA for better satellite imagery...", 
            "It must be very long route...",
            "Asking EX for cheaper rates..."
        ];
        this.interval = null;
        this.currentIndex = 0;
    }

    start() {
        if (!this.container) return;
        this.container.innerHTML = '<div class="loading-flow"></div>';
        this.currentIndex = 0;
        this.addStep();
        
        this.interval = setInterval(() => {
            if (this.currentIndex < this.messages.length - 1) {
                this.currentIndex++;
                this.addStep(this.messages[this.currentIndex]);
            } else {
                // Keep it alive if it's still running
                const text = this.fallbackMessages[Math.floor(Math.random() * this.fallbackMessages.length)];
                this.addStep(text);
            }
        }, 1700);
    }

    addStep(msgText) {
        const flowContainer = this.container.querySelector('.loading-flow');
        if (!flowContainer) return;
        
        const textToUse = msgText || this.messages[this.currentIndex];

        const step = document.createElement('div');
        step.className = 'loading-step';
        step.innerHTML = `
            <div class="step-dot"></div>
            <div class="step-text">${textToUse}</div>
        `;
        flowContainer.appendChild(step);
        
        // Auto scroll to bottom
        this.container.scrollTop = this.container.scrollHeight;
        
        // Trigger animation
        setTimeout(() => step.classList.add('active'), 50);
    }

    stop() {
        if (this.interval) {
            clearInterval(this.interval);
            this.interval = null;
        }
    }

    clear() {
        this.stop();
        if (this.container) {
            this.container.innerHTML = '';
        }
    }
}

// Export for use in map.html
window.RouteLoader = RouteLoader;
