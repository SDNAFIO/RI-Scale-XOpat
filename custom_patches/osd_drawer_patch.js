/**
 * OpenSeadragon 5.x Drawer compatibility patch
 * This patch provides backward compatibility for code that expects the older Drawer API
 */
(function() {
    // Only apply patch if OpenSeadragon is loaded
    if (typeof OpenSeadragon === 'undefined') {
        console.warn('OpenSeadragon not found, drawer patch not applied');
        return;
    }
    
    // Check if we need to apply the patch
    const version = OpenSeadragon.version;
    let majorVersion = 0;
    
    if (typeof version === 'string') {
        majorVersion = parseInt(version.split('.')[0]) || 0;
    }
    
    // Only apply if Drawer constructor is missing (newer versions)
    if (!OpenSeadragon.Drawer) {
        console.log('Applying OpenSeadragon drawer compatibility patch');
        
        // Add Drawer constructor for backward compatibility
        OpenSeadragon.Drawer = function(options) {
            console.warn('OpenSeadragon.Drawer is deprecated. Using compatibility layer.');
            
            // Return a mock object that provides the expected interface
            return {
                canvas: document.createElement('canvas'),
                context: null,
                destroy: function() {},
                canRotate: function() { return true; },
                getType: function() { return 'canvas'; }
            };
        };
    }
    
    // Patch existing viewer prototype to add drawer compatibility
    const originalOpen = OpenSeadragon.Viewer.prototype.open;
    OpenSeadragon.Viewer.prototype.open = function() {
        // Call original open
        const result = originalOpen.apply(this, arguments);
        
        // Add compatibility properties after opening
        const viewer = this;
        
        // Use a small timeout to ensure drawer is initialized
        setTimeout(function() {
            if (viewer.drawer && !viewer.drawer.canvas) {
                try {
                    // Define canvas property
                    Object.defineProperty(viewer.drawer, 'canvas', {
                        get: function() {
                            // Try to find the actual canvas
                            if (viewer.canvas) return viewer.canvas;
                            
                            const container = viewer.container || viewer.element;
                            if (container) {
                                const canvases = container.getElementsByTagName('canvas');
                                if (canvases.length > 0) {
                                    // Return the first canvas (usually the main viewer canvas)
                                    return canvases[0];
                                }
                            }
                            
                            // Fallback
                            console.warn('Canvas not found, using fallback');
                            const tempCanvas = document.createElement('canvas');
                            tempCanvas.width = 1;
                            tempCanvas.height = 1;
                            return tempCanvas;
                        },
                        configurable: true
                    });
                    
                    // Define context property
                    Object.defineProperty(viewer.drawer, 'context', {
                        get: function() {
                            const canvas = this.canvas;
                            if (!canvas || !canvas.getContext) return null;
                            try {
                                return canvas.getContext('2d');
                            } catch (e) {
                                console.warn('Unable to get 2D context:', e);
                                return null;
                            }
                        },
                        configurable: true
                    });
                    
                    console.log('Drawer compatibility properties added');
                } catch (e) {
                    console.warn('Failed to add drawer compatibility properties:', e);
                }
            }
        }, 100);
        
        return result;
    };
})(); 