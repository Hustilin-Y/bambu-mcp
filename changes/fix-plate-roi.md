### Fixed
- The empty-plate check's default ROI lay over the back wall and the right side frame and missed most of the bed, so a part in the middle or front of the plate went unseen. It now covers the bed as the P2S camera sees it (checked on a live frame). Stored references stay valid: the ROI is applied at compare time.
