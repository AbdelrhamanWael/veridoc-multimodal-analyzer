# Multimodal Upgrades (`feat/multimodal-layoutlmv3-yolo-hsv`)

This branch adds additive multimodal document understanding capabilities to **Veridoc** without altering or breaking the original 5-stage pipeline, `Rules (Original)` extraction, or Chat QA abstention behavior.

## 1. Fine-Tuned `LayoutLMv3-base` on `FUNSD`
- **Training Notebook:** `backend/scripts/train_layoutlmv3_funsd.ipynb` (Google Colab T4 GPU)
- **Split & Anti-Overfitting:** `train` (125) / `val` (24) / untouched official `test` (50); `stride=128` for training and `stride=0` for evaluation; `lr=2e-5`, `weight_decay=0.05`, `label_smoothing=0.1`, `max_grad_norm=1.0`, `gradient_accumulation_steps=4`, `ColorJitter` + bbox jitter on train only, inverse-frequency class weights capped at `3.0` for rare `HEADER`, and `EarlyStoppingCallback(patience=4)`.
- **Measured Evaluation (`backend/evaluation/layoutlmv3_funsd_metrics.json`, `best_step=225`):**
  - **Test F1:** `0.0288` → **`0.7733`** (`Precision: 0.7308`, `Recall: 0.8210`, `Accuracy: 0.7691`)
  - **Test Loss:** `2.0524` → **`1.1883`**
  - **Per-Label F1:** `HEADER: 0.4806` | `QUESTION: 0.8119` | `ANSWER: 0.7716`
- **Inference & Post-Processing (`backend/app/services/layoutlmv3_service.py`):**
  - Full-page sliding-window inference (`stride=128`) deduplicated back to original OCR word indices.
  - Spatial key-value pairing (`QUESTION → ANSWER` right/below) with multi-line `ANSWER` merging (`Bill To:`).
  - Multi-row table detection & grouping (`tables`) rendered in the `LayoutLMv3` tab (`frontend/src/components/app/LayoutLMv3Panel.tsx`).

## 2. `HSV` Color Masking (`Lab 1`)
- **Implementation:** `detect_and_mask_colored_ink` in `backend/app/services/image_processing.py`.
- Uses `cv2.cvtColor(..., cv2.COLOR_BGR2HSV)` + `cv2.inRange` to detect blue/red stamps (with red hue wrap-around `[0..10]` and `[170..180]`) and yellow highlighter marks.
- Gently lightens colored-ink regions for OCR only when coverage exceeds `0.002` (leaving clean B&W scans untouched).

## 3. `YOLO11n` Document Element Detector (`Labs 4 & 5`)
- **Training Notebook:** `backend/scripts/train_yolo_doc_elements.ipynb` (open `Francesco/signatures-xc8up` dataset + stamp overlays, `imgsz=640`, `epochs=40`, `patience=10`).
- **Measured Evaluation (`backend/evaluation/yolo_doc_elements_metrics.json`):**
  - **mAP@50:** **`0.9316`** | **mAP@50-95:** **`0.7460`**
  - **Precision:** **`0.9284`** | **Recall:** **`0.9145`** (`classes: {0: "signature", 1: "stamp"}`)
- **Service & Routes:** `backend/app/services/yolo_service.py` (`ultralytics` treated as optional; graceful `model_not_ready` fallback when `best.pt` is absent), `POST /api/documents/{doc_id}/detect-elements`, `GET /api/system/yolo-status`.

## 4. Late Fusion (`Combined AI` Tab)
- **Endpoint:** `POST /api/documents/{doc_id}/extract-combined`
- **UI:** `frontend/src/components/app/CombinedAIPanel.tsx` + multi-layer overlay in `DocumentViewer.tsx`.
- Combines `LayoutLMv3` text/tables + `YOLO11n` visual detections + `HSV` ink boxes on the same page viewer, with layer toggles, `Confidence` / `NMS IoU` sliders, and `iou(a, b) >= 0.15` overlap warnings (`backend/app/services/layout.py`).

## 5. Low-OCR Guard & Expanded Demo Suite
- **Low-OCR Guard:** `_is_noisy_sentence` and `_LOW_OCR_NOTE` in `backend/app/services/summarizer.py` prevent garbled OCR/chart noise from appearing as clean summaries.
- **Demo Suite:** `demo_docs/` (`01`–`09` + `README_DEMO.md`) covering forms, invoices, transcripts, certificates, unseen reports, signed/stamped contracts, and highlighted scans.

## Placing Local Model Weights (Not Tracked in Git)
Large model binaries (`*.safetensors`, `*.bin`, `*.pt`, `*.zip`) are excluded via `.gitignore`:
1. **LayoutLMv3:** Train with `backend/scripts/train_layoutlmv3_funsd.ipynb` and extract `layoutlmv3-funsd-final.zip` into `backend/models/layoutlmv3-funsd-final/`.
2. **YOLO11n:** Train with `backend/scripts/train_yolo_doc_elements.ipynb`, extract `yolo-doc-elements.zip` into `backend/models/yolo-doc-elements/` (so `best.pt` sits at `backend/models/yolo-doc-elements/best.pt`), and install `ultralytics` in `backend/.venv`.
