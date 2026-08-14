"""Face detection and recognition helpers built purely on OpenCV.

Uses OpenCV's Haar Cascade detector and LBPH (Local Binary Pattern Histograms)
recognizer. This avoids the `dlib` / `face_recognition` dependency which is
difficult to build on Python 3.14. All webcam capture, upload validation,
face encoding, and recognition go through this module so the rest of the app
never touches cv2 directly.
"""
import os
import time
import base64
import pickle

import numpy as np

try:
    import cv2
    _HAS_CV2 = True
except Exception:
    cv2 = None
    _HAS_CV2 = False

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_CASCADE_FILENAME = "haarcascade_frontalface_default.xml"

# Haar Cascade face detector (loaded lazily)
_cascade = None
_cascade_loaded = False


def _get_cascade():
    """Load the Haar Cascade XML from multiple candidate locations.

    Search order:
      1. Project root (next to face_utils.py)
      2. Current working directory
      3. static/ subdirectory
      4. OpenCV's bundled haarcascades directory
    Returns the CascadeClassifier or None if none can be loaded.
    """
    global _cascade, _cascade_loaded
    if _cascade_loaded:
        return _cascade
    _cascade_loaded = True
    if not _HAS_CV2:
        return None
    candidates = [
        os.path.join(_BASE_DIR, _CASCADE_FILENAME),
        os.path.join(os.getcwd(), _CASCADE_FILENAME),
        os.path.join(_BASE_DIR, "static", _CASCADE_FILENAME),
    ]
    try:
        candidates.append(cv2.data.haarcascades + _CASCADE_FILENAME)
    except Exception:
        pass
    for path in candidates:
        if path and os.path.exists(path):
            classifier = cv2.CascadeClassifier(path)
            if not classifier.empty():
                _cascade = classifier
                break
    return _cascade


def face_lib_available():
    """True if OpenCV and the cv2.face module (LBPH) are available."""
    if not _HAS_CV2:
        return False
    return hasattr(cv2, "face") and cv2.face is not None


def webcam_available():
    """True if OpenCV is installed (webcam support compiled in)."""
    return _HAS_CV2


def _detect_faces(gray_img):
    """Return a list of (x, y, w, h) face rectangles from a grayscale image."""
    cascade = _get_cascade()
    if cascade is None or cascade.empty():
        raise RuntimeError(
            "Haar Cascade face detector model not found. "
            f"Place '{_CASCADE_FILENAME}' in the project root next to face_utils.py. "
            f"Looked in: {_BASE_DIR}, {os.getcwd()}, "
            f"{os.path.join(_BASE_DIR, 'static')}."
        )
    faces = cascade.detectMultiScale(
        gray_img, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60)
    )
    return [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in faces]


def capture_from_webcam(save_dir, count=1):
    """Open the webcam, grab `count` frames, save to save_dir, return file paths."""
    if not _HAS_CV2:
        raise RuntimeError("OpenCV is not installed; cannot use the webcam.")
    os.makedirs(save_dir, exist_ok=True)
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise RuntimeError(
            "Could not open webcam. Check that a camera is connected "
            "and not in use by another application."
        )
    paths = []
    try:
        for i in range(count):
            ret, frame = cap.read()
            if not ret:
                raise RuntimeError("Failed to read frame from webcam.")
            fname = f"capture_{int(time.time())}_{i}.jpg"
            path = os.path.join(save_dir, fname)
            cv2.imwrite(path, frame)
            paths.append(path)
    finally:
        cap.release()
    return paths


def capture_from_upload(file_storage, save_dir):
    """Save an uploaded image (from Flask request) to disk and return its path."""
    if not _HAS_CV2:
        raise RuntimeError("OpenCV is not installed; cannot process uploaded images.")
    os.makedirs(save_dir, exist_ok=True)
    import secrets as _s
    fname = _s.token_hex(8) + "_" + (file_storage.filename or "photo.jpg")
    path = os.path.join(save_dir, fname)
    file_storage.save(path)
    img = cv2.imread(path)
    if img is None:
        if os.path.exists(path):
            os.remove(path)
        raise ValueError("Uploaded file is not a valid image.")
    return path


def encode_face(image_path):
    """Detect the largest face in the image and return a JSON-serializable encoding.

    The encoding is a base64-encoded pickle of the 64x64 equalized grayscale
    face patch, which is compared later via LBPH histogram matching.

    Raises ValueError if no face or multiple faces are detected.
    """
    if not face_lib_available():
        raise RuntimeError("OpenCV face module (cv2.face) is not installed.")
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError("Cannot read image file.")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    faces = _detect_faces(gray)
    if not faces:
        raise ValueError("No face detected in the image.")
    if len(faces) > 1:
        raise MultipleFacesError(
            f"{len(faces)} faces detected. Please upload a photo with only one person."
        )
    # Use the largest face
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    face_patch = cv2.resize(gray[y:y + h, x:x + w], (64, 64))
    encoding_bytes = pickle.dumps(face_patch)
    encoding_b64 = base64.b64encode(encoding_bytes).decode("ascii")
    return encoding_b64


class MultipleFacesError(ValueError):
    """Raised when more than one face is detected during registration."""
    pass


def _decode_encoding(encoding_b64):
    """Decode a base64-encoded face patch back to a numpy array."""
    raw = base64.b64decode(encoding_b64)
    return pickle.loads(raw)


def recognize_faces(image_path, known_encodings, tolerance=60.0):
    """Compare faces in image_path against known_encodings using LBPH.

    Args:
        image_path: Path to the image to analyze.
        known_encodings: list of dicts {"id": student_id, "encoding": base64_str,
                         "name": student_name (optional)}.
        tolerance: LBPH confidence threshold. Lower is stricter.
                  Confidence below this value = match. Default 60.0.

    Returns:
        list of dicts: [{"id": student_id, "name": name, "box": (x,y,w,h),
                         "confidence": float}] for matched faces,
        plus {"id": None, "name": "Unknown Face", "box": ..., "confidence": float}
        for unmatched faces.
    """
    if not face_lib_available():
        raise RuntimeError("OpenCV face module (cv2.face) is not installed.")
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError("Cannot read image file.")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    faces = _detect_faces(gray)
    if not faces:
        return []
    if not known_encodings:
        return [
            {"id": None, "name": "Unknown Face", "box": f, "confidence": -1.0}
            for f in faces
        ]

    # Build LBPH recognizer with all known faces
    recognizer = cv2.face.LBPHFaceRecognizer_create(
        radius=1, neighbors=8, grid_x=8, grid_y=8
    )
    labels = []
    images = []
    label_to_id = {}
    label_to_name = {}
    for idx, k in enumerate(known_encodings):
        patch = _decode_encoding(k["encoding"])
        images.append(patch)
        labels.append(idx)
        label_to_id[idx] = k["id"]
        label_to_name[idx] = k.get("name", f"Student {k['id']}")
    recognizer.train(images, np.array(labels))

    results = []
    matched_ids = set()
    for (x, y, w, h) in faces:
        test_face = cv2.resize(gray[y:y + h, x:x + w], (64, 64))
        label, confidence = recognizer.predict(test_face)
        if confidence <= tolerance:
            sid = label_to_id.get(label)
            if sid is not None and sid not in matched_ids:
                matched_ids.add(sid)
                results.append({
                    "id": sid,
                    "name": label_to_name.get(label, f"Student {sid}"),
                    "box": (x, y, w, h),
                    "confidence": float(confidence),
                })
            elif sid is not None and sid in matched_ids:
                # Same student detected again in a second face box — skip
                pass
            else:
                results.append({
                    "id": None, "name": "Unknown Face",
                    "box": (x, y, w, h), "confidence": float(confidence),
                })
        else:
            results.append({
                "id": None, "name": "Unknown Face",
                "box": (x, y, w, h), "confidence": float(confidence),
            })
    return results


def draw_boxes(image_path, recognition_results, out_path):
    """Annotate image with boxes, names, and confidence, then save to out_path.

    Args:
        image_path: Source image path.
        recognition_results: Output from recognize_faces() — list of dicts
                             with "box", "name", "confidence".
        out_path: Where to save the annotated image.
    """
    if not _HAS_CV2:
        return out_path
    img = cv2.imread(image_path)
    if img is None:
        return out_path
    for r in recognition_results:
        x, y, w, h = r["box"]
        name = r.get("name", "Unknown")
        is_match = r.get("id") is not None
        color = (0, 200, 0) if is_match else (0, 0, 200)
        cv2.rectangle(img, (x, y), (x + w, y + h), color, 2)
        # Label background
        label_text = name
        if is_match and "confidence" in r and r["confidence"] >= 0:
            label_text = f"{name} ({r['confidence']:.1f})"
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.5
        thickness = 1
        (tw, th), baseline = cv2.getTextSize(label_text, font, font_scale, thickness)
        cv2.rectangle(
            img, (x, y - th - baseline - 4), (x + tw + 4, y), color, -1
        )
        cv2.putText(
            img, label_text, (x + 2, y - baseline - 2),
            font, font_scale, (255, 255, 255), thickness, cv2.LINE_AA,
        )
    cv2.imwrite(out_path, img)
    return out_path
