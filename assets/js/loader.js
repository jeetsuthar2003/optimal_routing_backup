class RouteLoader {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.messages = [
            "Plotting the perfect path across the map...",
            "Negotiating prices with local gas stations...",
            "Crunching numbers for maximum savings...",
            "Ensuring your truck doesn't run dry...",
            "Polishing your route for a smooth ride...",
            "Almost there, just finalizing the details..."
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
                this.addStep();
            } else {
                this.stop();
            }
        }, 1200);
    }

    addStep() {
        const flowContainer = this.container.querySelector('.loading-flow');
        if (!flowContainer) return;

        const step = document.createElement('div');
        step.className = 'loading-step';
        step.innerHTML = `
            <div class="step-dot"></div>
            <div class="step-text">${this.messages[this.currentIndex]}</div>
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
