/**
 * api.ts  -  TypeScript versions of the shapes our backend sends us.
 *
 * WHAT IT DOES:
 *   Describes, in TypeScript, exactly what `POST /api/analyze` returns.
 *   These types mirror the Python models in the backend:
 *       Severity       <->  backend/app/schemas/finding.py   (Severity)
 *       Finding        <->  backend/app/schemas/finding.py   (Finding)
 *       Verdict        <->  backend/app/schemas/analysis.py  (Verdict)
 *       FileInfo       <->  backend/app/schemas/analysis.py  (FileInfo)
 *       AnalysisResult <->  backend/app/schemas/analysis.py  (AnalysisResult)
 *       SectionScore   <->  backend/app/services/sections.py (SectionScore)
 *       ScoreBreakdown <->  backend/app/services/combiner.py (CombinedScore)
 *       HeatmapResult  <->  backend/app/services/forensics/heatmap.py (HeatmapResult)
 *
 * WHY IT IS USEFUL:
 *   Types exist only while we write code (they vanish in the browser).
 *   But the editor then knows every field name, so a typo like
 *   `result.risk_scor` is flagged immediately instead of breaking at runtime.
 *
 * KEEP IN SYNC:
 *   If a backend model changes, change it here too. Later we will generate
 *   this file automatically from FastAPI's OpenAPI spec.
 *
 * NOTE ON NAMES:
 *   Field names stay in snake_case (`risk_score`, `size_bytes`) because that
 *   is exactly what the backend sends in its JSON.
 */

/** How serious a finding is, from harmless to worst. */
export type Severity = "info" | "low" | "medium" | "high" | "critical";

/** The overall conclusion shown to the user as one big label.
 *  "unchecked" = not enough checks for an overall verdict yet (never an all-clear). */
export type Verdict = "unchecked" | "authentic" | "suspicious" | "manipulated" | "malicious";

/** One observation produced by one analysis tool. */
export interface Finding {
  /** Which tool made it, e.g. "ela", "metadata", "trailing-data". */
  tool: string;
  severity: Severity;
  /** Short headline for lists and cards. */
  title: string;
  /** Longer plain-language explanation. */
  detail: string;
  /** Optional extra proof (numbers, offsets, links). `null` = none.
   *  Every tool has different evidence, so the shape is open. */
  evidence: Record<string, unknown> | null;
}

/** Basic facts about the uploaded file. */
export interface FileInfo {
  /** Cleaned filename. Still user-supplied text: never insert it as raw HTML. */
  filename: string;
  size_bytes: number;
  /** REAL type found from magic bytes, e.g. "image/jpeg". */
  mime_type: string;
  /** Image format from Pillow, e.g. "JPEG". `null` if unknown. */
  format: string | null;
  width: number | null;
  height: number | null;
  /** SHA-256 fingerprint of the file (64 hex characters). */
  sha256: string;
}

/** Phase 2 digest tool <-> backend/app/services/forensics/digest.py. */
export interface DigestResult {
  md5: string;
  sha1: string;
  /** The one to trust; MD5 and SHA-1 are kept for database lookups. */
  sha256: string;
  size_bytes: number;
  /** Extension from the uploaded name, e.g. "jpg". `null` = none. */
  extension: string | null;
  /** Does the extension fit the real type? `null` = nothing to check. */
  extension_matches: boolean | null;
  /** "Looks the same" fingerprints of the picture. `null` = unreadable. */
  perceptual?: PerceptualHashes | null;
  findings: Finding[];
}

/** "Check on VirusTotal" <-> backend/app/services/security/virustotal.py. */
export interface VirusTotalResult {
  status: "found" | "not_found" | "disabled" | "bad_key" | "limit" | "unavailable";
  sha256: string;
  /** Antivirus programs that call the file malicious / suspicious / ... */
  malicious: number;
  suspicious: number;
  harmless: number;
  undetected: number;
  /** Programs that gave an answer (the four above together). */
  engines: number;
  /** e.g. "JPEG", "Win32 EXE" (untrusted text from VirusTotal). */
  type_description: string;
  /** ISO dates. */
  first_seen: string | null;
  last_analysis: string | null;
  /** VirusTotal's page for the file ("" when there is none). */
  report_url: string;
  /** One plain sentence to show. */
  message: string;
  /** Answered from the server's 1-hour memory. */
  cached: boolean;
}

/** 16 hex characters each; stay almost equal for resized or re-saved copies. */
export interface PerceptualHashes {
  phash: string;
  dhash: string;
  ahash: string;
}

/** What the existing tools say about one of two compared files (compare.py). */
export interface ImageFacts {
  width: number | null;
  height: number | null;
  format: string | null;
  size_bytes: number;
  sha256: string;
  jpeg_quality: number | null;
  camera: string | null;
  taken_at: string | null;
  software: string | null;
}

/** A changed area, as fractions (0-1) of the first picture. */
export interface ChangedArea {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** POST /api/compare: two images compared. */
export interface CompareResult {
  identical_files: boolean;
  first: ImageFacts;
  second: ImageFacts;
  first_hashes: PerceptualHashes | null;
  second_hashes: PerceptualHashes | null;
  phash_distance: number | null;
  dhash_distance: number | null;
  ahash_distance: number | null;
  relation: "identical" | "same" | "similar" | "different" | "unknown";
  summary: string;
  same_shape: boolean;
  /** Share changed beyond saving noise; null = not compared pixel by pixel. */
  changed_share: number | null;
  matching_share: number | null;
  areas: ChangedArea[];
  /** The second picture scaled to the first's shape (JPEG data URL). */
  second_image: string | null;
  /** Faded first picture with the changes in saffron (PNG data URL). */
  difference_image: string | null;
  work_width: number;
  work_height: number;
  note: string;
}

/** A position in decimal degrees. latitude + = north, longitude + = east. */
export interface GpsPosition {
  latitude: number;
  longitude: number;
}

/** How the picture itself is stored (exiftool's "File" group)
 *  <-> backend/app/services/forensics/file_structure.py.
 *  Read from the image header. Fields that do not apply are `null`. */
export interface FileStructureResult {
  /** "JPEG" or "PNG". `null` = format not read (yet). */
  format: string | null;
  image_width: number | null;
  image_height: number | null;
  // JPEG
  /** e.g. "Baseline DCT, Huffman coding". */
  encoding_process: string | null;
  progressive: boolean | null;
  bits_per_sample: number | null;
  color_components: number | null;
  /** e.g. "YCbCr4:2:0 (2 2)". */
  ycbcr_subsampling: string | null;
  // PNG
  bit_depth: number | null;
  /** e.g. "RGB with Alpha". */
  color_type: string | null;
  interlaced: boolean | null;
}

/** The camera maker's private EXIF block
 *  <-> backend/app/services/forensics/maker_notes.py. */
export interface MakerNotesResult {
  present: boolean;
  /** Bytes in the block. */
  size: number;
  /** Maker named by the block's signature, e.g. "Nikon". `null` = no signature. */
  signature_maker: string | null;
  /** Values exifread could decode, e.g. { "ShutterCount": "12345" }. Untrusted text. */
  tags: Record<string, string>;
  findings: Finding[];
}

/** Phase 2 metadata tool <-> backend/app/services/forensics/metadata.py.
 *  All text here comes from inside the photo: untrusted, show it as text only. */
/** One step of the XMP edit history (xmpMM:History). */
export interface XmpEvent {
  /** "created", "saved", "converted", "derived", "edited" ... */
  action: string | null;
  /** ISO date-time as written in the file, e.g. "2024-03-01T10:22:33+05:30". */
  when: string | null;
  /** "Adobe Photoshop 25.0 (Windows)" */
  software: string | null;
  /** "/" = the whole image, "/metadata" ... */
  changed: string | null;
  /** "from image/png to image/jpeg" */
  parameters: string | null;
}

/**
 * The XMP block <-> backend/app/services/forensics/xmp.py. Written by
 * whoever made the file: untrusted text, shown as plain text only.
 */
export interface XmpResult {
  present: boolean;
  /** false = found but broken, too large or refused for safety. */
  readable: boolean;
  size: number;
  /** JPEG "extended XMP" was joined in. */
  extended: boolean;
  creator_tool: string | null;
  create_date: string | null;
  modify_date: string | null;
  metadata_date: string | null;
  document_id: string | null;
  original_document_id: string | null;
  instance_id: string | null;
  derived_from: Record<string, string>;
  /** At most 50 steps; `history_count` is the real number. */
  history: XmpEvent[];
  history_count: number;
  history_software: string[];
  /** Photoshop's older plain-text history. */
  photoshop_history: string | null;
  /** Other files placed or pasted in (Photoshop); first 10 IDs listed. */
  ancestors_count: number;
  ancestors: string[];
  camera_raw: boolean;
  /** IPTC digital source type, e.g. "trainedAlgorithmicMedia" (made by AI). */
  ai_source: string | null;
  creators: string[];
  rights: string | null;
  description: string | null;
  has_gps: boolean;
  /** Short names of the XMP groups used: "photoshop", "crs", "GCamera" ... */
  namespaces: string[];
  /** The XML itself, cut short. */
  packet: string | null;
  findings: Finding[];
}

export interface MetadataResult {
  has_exif: boolean;
  camera_make: string | null;
  camera_model: string | null;
  /** Last program that saved the image. */
  software: string | null;
  /** "2026-11-30 18:42:07" from the camera's clock. */
  taken_at: string | null;
  modified_at: string | null;
  gps: GpsPosition | null;
  /** From the image header: filled even when there is no EXIF. */
  file: FileStructureResult;
  /** Values worked out from several tags (exiftool's "Composite" group),
   *  e.g. { "Megapixels": "12.0", "Light Value": "8.2" }. Lines whose
   *  inputs were missing or nonsense are simply not there. */
  composite: Record<string, string>;
  /** The camera maker's private block (signature, decoded values). */
  maker_notes: MakerNotesResult;
  /** The XMP block: edit history, pasted-in files, AI label. Optional:
   *  older servers do not send it. */
  xmp?: XmpResult;
  /** Captions and credits (IPTC). */
  iptc?: IptcResult;
  /** The ICC colour profile. */
  icc?: IccResult;
  /** JPEG comments (COM blocks). */
  comment?: JpegCommentResult;
  /** Every readable tag, e.g. { "Image Make": "OPPO" }. */
  tags: Record<string, string>;
  findings: Finding[];
}

/** Phase 2 JPEG quality tool <-> backend/app/services/forensics/jpeg_quality.py. */
export interface JpegQualityResult {
  /** false for PNG, WebP, ... (the tool does not apply). */
  is_jpeg: boolean;
  /** Best estimate, 1-100. `null` if not a JPEG or unreadable. */
  estimated_quality: number | null;
  /** true = standard tables at that quality; false = custom (camera or editor). */
  standard_tables: boolean | null;
  table_count: number;
  /** Raw compression tables, 64 numbers each. */
  luminance_table: number[] | null;
  chrominance_table: number[] | null;
  findings: Finding[];
}

/** One area with an unusual error level. x, y = its centre, 0 to 1. */
export interface ElaHotspot {
  x: number;
  y: number;
  /** How far it stands out from the typical level (higher = more). */
  strength: number;
}

/** Phase 2 ELA tool <-> backend/app/services/forensics/ela.py. */
export interface ElaResult {
  applicable: boolean;
  source_format: string | null;
  resave_quality: number;
  analysed_width: number | null;
  analysed_height: number | null;
  /** true = very large image was scaled down first (weakens ELA a little). */
  downscaled: boolean;
  max_error: number | null;
  mean_error: number | null;
  /** The ELA picture as "data:image/webp;base64,...": usable as <img src>. */
  image: string | null;
  hotspots: ElaHotspot[];
  findings: Finding[];
}

/** One run of readable text found in the file. Untrusted: show as text only. */
export interface FoundString {
  text: string;
  /** Position in the file, in bytes from the start. */
  offset: number;
  /** "metadata" = a text block, "after-end" = after the image's end, "file" = whole-file scan. */
  region: "metadata" | "after-end" | "file";
}

/** One recognised part of the data after the image <-> trailer.py. */
export interface TrailerPiece {
  kind: "jpeg" | "mp4" | "samsung-sef" | "json" | "padding";
  /** Readable, e.g. "Motion photo video (MP4)". */
  label: string;
  /** Position inside the trailer, in bytes. */
  offset: number;
  size: number;
}

/** What the bytes after the image are <-> backend/app/services/forensics/trailer.py. */
export interface TrailerResult {
  size: number;
  pieces: TrailerPiece[];
  /** Bytes that fit no known phone piece. */
  unknown_bytes: number;
  /** true = every byte is known phone data. */
  recognised: boolean;
  /** "Samsung", "Google or Samsung (motion photo)", a device name from JSON ... */
  device_hint: string | null;
}

/** Phase 2 strings tool <-> backend/app/services/forensics/strings.py. */
/** A file or encoded payload found inside a metadata block. */
export interface HiddenPayload {
  /** "ZIP archive (or Office / JAR file)", "script or commands" ... */
  kind: string;
  /** "file inside metadata" or "base64 inside metadata". */
  how: string;
  offset: number;
  size: number;
  /** First readable characters, for scripts. */
  preview: string;
}

export interface StringsResult {
  /** How many were found before the 300 cap. */
  total_found: number;
  strings: FoundString[];
  /** Unusual web addresses only (format addresses like ns.adobe.com are left out). */
  urls: string[];
  emails: string[];
  /** Text that looks like program code or shell commands. */
  code_like: FoundString[];
  /** Files or base64 payloads hidden inside the metadata blocks. */
  hidden_payloads: HiddenPayload[];
  /** Bytes after the image's end marker (never shown by viewers). */
  bytes_after_end: number;
  /** What those bytes are. `null` when there is nothing after the end. */
  trailer: TrailerResult | null;
  findings: Finding[];
}

/** One area with unusually little grain. x, y = its centre, 0 to 1. */
export interface NoiseHotspot {
  x: number;
  y: number;
  /** Its grain as a share of similar areas (0.1 = 10 %). */
  ratio: number;
  /** Share of the photo it covers. */
  area_share: number;
}

/** Phase 3 noise tool <-> backend/app/services/forensics/noise.py. */
export interface NoiseResult {
  applicable: boolean;
  analysed_width: number | null;
  analysed_height: number | null;
  downscaled: boolean;
  /** Pixels per side of one measured square. */
  square_size: number | null;
  /** Median grain of the photo, 0-255 scale. */
  typical_noise: number | null;
  /** Share of squares that stood out as too smooth. */
  smooth_share: number | null;
  /** Noise map as "data:image/webp;base64,..." (bright = more grain). */
  image: string | null;
  hotspots: NoiseHotspot[];
  findings: Finding[];
}

/** Two areas of the photo that are copies of each other. Positions are
 *  the centres of the copies, 0 to 1. A = the upper copy, B = the other. */
export interface ClonePair {
  a_x: number;
  a_y: number;
  b_x: number;
  b_y: number;
  /** How far B is from A, in pixels of the original photo. */
  shift_x: number;
  shift_y: number;
  /** Share of the photo each copy covers (0.03 = 3 %). */
  area_share: number;
  /** Matching 16 x 16 blocks behind it (more = stronger evidence). */
  matches: number;
  /** Share of perfectly flat pixels in both copies. */
  flat_share?: number;
  /** Computer-drawn (text, logo, icon): reported LOW, not HIGH. */
  graphic?: boolean;
}

/** Phase 3 copy-move tool <-> backend/app/services/forensics/copy_move.py. */
export interface CopyMoveResult {
  applicable: boolean;
  analysed_width: number | null;
  analysed_height: number | null;
  blocks_compared: number;
  /** A repeating pattern (tiles, bricks ...) was seen and set aside. */
  pattern_detected: boolean;
  clones: ClonePair[];
  /** Faded photo with copy A in saffron and copy B in teal,
   *  "data:image/webp;base64,...". `null` when nothing was copied. */
  image: string | null;
  findings: Finding[];
}

/** An area whose JPEG history differs from the rest. x, y = its centre, 0 to 1. */
export interface GhostArea {
  x: number;
  y: number;
  area_share: number;
  /** Quality of the ghost this area HAS (pasted from another JPEG), or
   *  `null` when it is the area that LACKS the photo's earlier ghost. */
  ghost_quality: number | null;
}

/** Phase 3 JPEG ghost tool <-> backend/app/services/forensics/jpeg_ghost.py. */
export interface JpegGhostResult {
  /** false for non-JPEG, tiny or unreadable files. */
  applicable: boolean;
  /** Quality of the last save (from the compression tables). */
  last_quality: number | null;
  qualities_tested: number[];
  /** Very big photo: only a centre crop was checked. */
  cropped: boolean;
  /** The whole photo was saved before at about this quality, or `null`. */
  earlier_quality: number | null;
  /** Share of detailed squares carrying that earlier ghost. */
  ghost_share: number | null;
  areas: GhostArea[];
  /** Ghost map, "data:image/webp;base64,..." (dark = carries the ghost). */
  image: string | null;
  /** The quality the ghost map was made at. */
  map_quality: number | null;
  findings: Finding[];
}

/** One suspicious area on the forensic heatmap. All positions and sizes
 *  are 0 to 1 of the upright photo. */
export interface HeatmapRegion {
  /** Centre. */
  x: number;
  y: number;
  /** Bounding box. */
  left: number;
  top: number;
  width: number;
  height: number;
  /** Share of the photo it covers. */
  area_share: number;
  /** Hottest heatmap value inside, 0-1. */
  peak: number;
  /** Tools pointing at it: "ela", "noise", "copy-move", "jpeg-ghost". */
  tools: string[];
  /** tools.length: 2 or more means the tools agree on this spot. */
  agreeing: number;
}

/** Phase 7 forensic heatmap <-> backend/app/services/forensics/heatmap.py.
 *  ELA, noise, copy-move and JPEG ghost laid on top of each other. Makes no
 *  findings of its own. */
export interface HeatmapResult {
  /** false when no tool could give a grid. */
  applicable: boolean;
  /** Tools that gave a grid / tools that could not judge this photo. */
  tools_used: string[];
  tools_missing: string[];
  /** Size of the common grid (96 cells on the long side). */
  rows: number | null;
  cols: number | null;
  /** Share of the photo that is "hot" (0.5 or more). */
  hot_share: number | null;
  /** At most 5, agreeing regions first. */
  regions: HeatmapRegion[];
  /** Overlay, "data:image/webp;base64,..." WITH transparency: clear where
   *  calm, yellow -> red where suspicious. Lay it over the photo. */
  image: string | null;
}

/** How combed one colour's histogram is (histogram.py). */
export interface ChannelComb {
  channel: "red" | "green" | "blue";
  /** Brightness values with enough pixels to judge. */
  judged_values: number;
  /** Values far below their two neighbours. */
  gaps: number[];
  /** Values far above their two neighbours. */
  spikes: number[];
  /** (gaps + spikes) / judged_values. */
  comb_share: number;
}

/** Phase 3 histogram tool <-> backend/app/services/forensics/histogram.py. */
export interface HistogramResult {
  applicable: boolean;
  pixels_read: number;
  /** Big photo: every n-th pixel was read (exact values, no averaging). */
  sampled: boolean;
  /** 256 pixel counts each, brightness 0-255. Empty when not applicable. */
  red: number[];
  green: number[];
  blue: number[];
  luminance: number[];
  /** false = drawing / screenshot: the comb is not judged. */
  photo_like: boolean | null;
  channels: ChannelComb[];
  combed: boolean;
  /** false for JPEGs: their saving hides the comb. */
  comb_visible: boolean | null;
  /** Share of pixels with brightness 0-1 / 254-255. */
  shadows_clipped: number | null;
  highlights_clipped: number | null;
  findings: Finding[];
}

/** Phase 3 luminance gradient view <-> backend/app/services/forensics/luminance_gradient.py.
 *  A view only: its one note is INFO and never changes the verdict. */
export interface LuminanceGradientResult {
  applicable: boolean;
  analysed_width: number | null;
  analysed_height: number | null;
  downscaled: boolean;
  /** Slope that shows as full brightness (0-255 per pixel). Under 1 = almost flat. */
  full_strength: number | null;
  /** The gradient picture, "data:image/webp;base64,...". Colour = direction
   *  brightness rises (red = right, hue 0.25 = up, cyan = left, 0.75 = down),
   *  brightness = how steep. */
  image: string | null;
  findings: Finding[];
}

/** One colour component of the PCA view. */
export interface PcaComponent {
  /** 1, 2 or 3 (biggest first). */
  number: number;
  /** Share of all colour variation, 0-1. */
  variance_share: number;
  /** Direction in (R, G, B), unit length. */
  axis: number[];
  /** Grey picture, "data:image/webp;base64,...". Mid-grey = the photo's average. */
  image: string | null;
}

/** Phase 3 PCA view <-> backend/app/services/forensics/pca.py. A view only. */
export interface PcaResult {
  applicable: boolean;
  analysed_width: number | null;
  analysed_height: number | null;
  downscaled: boolean;
  /** Average colour (R, G, B), 0-255. */
  mean_colour: number[] | null;
  /** Colour left over after component 1, in 0-255 levels. */
  colour_left: number | null;
  /** Grey, one tint or washed out: components 2 and 3 show mostly noise. */
  grey_like: boolean;
  /** Empty for a single flat colour. */
  components: PcaComponent[];
  findings: Finding[];
}

/** Address for a GPS position <-> backend/app/services/location/nominatim.py. */
export interface AddressResult {
  /** found / not_found (e.g. open sea) / unavailable (slow, down) / disabled (site owner) */
  status: "found" | "not_found" | "unavailable" | "disabled";
  place_name: string | null;
  road: string | null;
  suburb: string | null;
  city: string | null;
  state: string | null;
  postcode: string | null;
  country: string | null;
  /** Two letters, e.g. "IN". */
  country_code: string | null;
  display_name: string | null;
  osm_url: string | null;
  /** What actually left our server (rounded to about 100 m). */
  sent_latitude: number | null;
  sent_longitude: number | null;
  source: string;
  /** Must be shown with the address: "© OpenStreetMap contributors". */
  attribution: string;
  license_url: string;
}

/** Phase 5 GPS from EXIF <-> backend/app/services/location/exif_gps.py. */
export interface GpsResult {
  has_gps_block: boolean;
  /** "pillow" or "exifread" (the backup reader). */
  reader: string | null;
  /** + north / - south. Null when the block has no usable position. */
  latitude: number | null;
  /** + east / - west. */
  longitude: number | null;
  /** Metres; negative = below sea level. */
  altitude_m: number | null;
  /** Where the camera pointed: 0 = north, 90 = east. */
  direction_deg: number | null;
  direction_ref: string | null;
  /** How far off the position may be, metres. */
  accuracy_m: number | null;
  gps_time_utc: string | null;
  camera_time: string | null;
  /** Camera (in UTC) minus GPS, minutes. */
  clock_difference_min: number | null;
  /** Worked out from the clocks when the phone wrote no zone, e.g. "+05:30". */
  inferred_zone: string | null;
  /** null = could not compare. */
  clocks_agree: boolean | null;
  map_url: string | null;
  address: AddressResult | null;
  findings: Finding[];
}

/** One line of text read from the photo. */
export interface OcrLine {
  text: string;
  /** How sure the reader is, 0-100 (average of its words). */
  confidence: number;
  /** [x, y, width, height] as fractions (0-1) of the picture. */
  box: [number, number, number, number];
  /** Main writing system, e.g. "Latin", "Gurmukhi", "Devanagari". */
  script: string | null;
}

/** Phase 5 OCR <-> backend/app/services/location/ocr.py. Text is untrusted. */
export interface OcrResult {
  status: "found" | "no_text" | "unavailable" | "disabled" | "failed";
  /** Why there is no text (not installed, too slow ...). */
  message: string | null;
  /** e.g. "Tesseract 5.5.0". */
  engine: string | null;
  /** Tesseract language codes used, e.g. ["eng", "hin", "pan"]. */
  languages: string[];
  /** Wanted but not installed on the server. */
  missing_languages: string[];
  analysed_width: number | null;
  analysed_height: number | null;
  /** All lines, one per row. */
  text: string;
  lines: OcrLine[];
  /** Writing systems found, most letters first. */
  scripts: string[];
  word_count: number;
  /** More text than the server keeps. */
  truncated: boolean;
  findings: Finding[];
}

/**
 * "Ask AI where this is" <-> backend/app/services/location/gemini.py
 * (POST /api/place-guess). ALWAYS an AI guess, never a fact. All texts come
 * from the AI: untrusted, shown as plain text only.
 */
/** One photo of an AI-guessed place, from Wikimedia Commons (place_photos.py). */
export interface PlacePhoto {
  title: string;
  /** https://upload.wikimedia.org/... or thumb.wikimedia.org (checked by the server). */
  thumb_url: string;
  thumb_width: number | null;
  thumb_height: number | null;
  /** The file's page on commons.wikimedia.org. */
  page_url: string;
  author: string | null;
  license: string | null;
  license_url: string | null;
}

/** POST /api/place-photos. */
export interface PlacePhotos {
  status: "found" | "none" | "unavailable" | "disabled" | "skipped";
  photos: PlacePhoto[];
  searched_by: "position" | "name" | null;
  query: string | null;
  note: string;
  source: string;
}

/** POST /api/place-summary: Wikipedia about the AI-guessed place (wikipedia.py). */
export interface PlaceSummary {
  status: "found" | "none" | "unavailable" | "disabled" | "skipped";
  title: string | null;
  summary: string | null;
  /** https://en.wikipedia.org/wiki/... (checked by the server). */
  page_url: string | null;
  latitude: number | null;
  longitude: number | null;
  /** From the AI's estimated position to Wikipedia's position for the article. */
  distance_km: number | null;
  /** distance_km over 50 km: probably an article about another place. */
  far_from_guess: boolean;
  query: string | null;
  note: string;
  source: string;
  license: string;
  license_url: string;
}

export interface PlaceGuess {
  /** found / unknown (AI could not tell) / busy (free limit used up) /
   *  blocked (Google's safety filter) / unavailable / disabled */
  status: "found" | "unknown" | "busy" | "blocked" | "unavailable" | "disabled";
  place_name: string | null;
  city: string | null;
  /** State or province. */
  region: string | null;
  country: string | null;
  country_code: string | null;
  /** The AI's ESTIMATE of the position, not a measurement. */
  latitude: number | null;
  longitude: number | null;
  confidence: "low" | "medium" | "high" | null;
  /** What in the picture the AI used ("Gurmukhi script on signs"). */
  clues: string[];
  /** Why there is no guess: a short sentence from OUR server, safe to show. */
  reason: string | null;
  /** What left our server, for the privacy note. */
  sent_width: number | null;
  sent_height: number | null;
  sent_text_lines: number;
  model: string | null;
  source: string;
  is_ai_guess: boolean;
}

/** Phase 3 thumbnail tool <-> backend/app/services/forensics/thumbnail.py. */
export interface ThumbnailResult {
  /** Did the file carry an EXIF preview at all? */
  has_thumbnail: boolean;
  /** false if it could not be compared (too small, unreadable). */
  compared: boolean;
  /** Preview size as stored, e.g. 160 x 120. */
  width: number | null;
  height: number | null;
  /** The preview, turned upright, as "data:image/png;base64,...". */
  image: string | null;
  /** Black bars were trimmed off before comparing. */
  letterboxed: boolean;
  /** Same shape as the picture? false = the picture was cropped. */
  aspect_matches: boolean | null;
  /** 0-255, lower = more alike. */
  mean_difference: number | null;
  /** -1..1, 1 = same picture. */
  correlation: number | null;
  /** Worst grid cell after evening out brightness, 0-255. */
  worst_area_difference: number | null;
  findings: Finding[];
}

/** Phase 4 steganography tool <-> backend/app/services/forensics/stego.py. */
export interface ChannelStego {
  channel: "red" | "green" | "blue" | "grey";
  /** Chi-square p over the whole image (1 = pairs of values made equal). */
  chi_p_full: number;
  /** ... and the across pairs say it is not just a smooth histogram. */
  chi_written_full: boolean;
  /** Share from the top that looks written (0-1). */
  chi_embedded_share: number;
  /** RS analysis: share of pixels carrying hidden bits (0-1). */
  rs_estimate: number;
  /** p of each slice, top to bottom. */
  chi_curve: number[];
}

export interface BitPlane {
  channel: ChannelStego["channel"];
  /** 0 = the lowest bit. */
  bit: number;
  /** Black-and-white PNG data URL. */
  image: string;
}

export interface StegoResult {
  /** Were the tests run? (Not for JPEG, palette or tiny images.) */
  applicable: boolean;
  /** Why not, when they were not. */
  reason: string;
  image_format: string;
  /** 1 = every row was used; n = every n-th row (big images). */
  sampled_rows_every: number;
  channels: ChannelStego[];
  planes: BitPlane[];
  rs_estimate: number;
  chi_embedded_share: number;
  findings: Finding[];
}

/** One way of reading the lowest bits that gave a file or text (stego_pixel.py). */
export interface PixelHit {
  /** "rgb" | "bgr" | "r" | "g" | "b" | "rgba" | "a" | "grey" */
  channels: string;
  /** 1 = bit 0 only, 2 = bits 1 and 0 */
  bits: number;
  order: "rows" | "columns";
  /** "msb" = highest bit first */
  bit_order: "msb" | "lsb";
  /** A file type ("ZIP archive ..."), "text" or "code" */
  kind: string;
  /** 0, or 4 when a 4-byte length came first */
  offset: number;
  /** First readable characters (text and code). Untrusted: shown as text only. */
  preview: string;
  /** Characters of readable text in a row (0 for files). */
  length: number;
}

/** Steganography engine 1, Pixel <-> backend/app/services/forensics/stego_pixel.py. */
export interface StegoPixelResult {
  /** false for JPEG, palette and other non-lossless images. */
  applicable: boolean;
  reason: string | null;
  ways_tried: number;
  hits: PixelHit[];
  findings: Finding[];
}

/** One colour of the Statistical engine (stego_stats.py). */
export interface ChannelStats {
  channel: "red" | "green" | "blue" | "grey";
  /** Sample Pairs Analysis: share of pixels with hidden bits (0-1). */
  spa_estimate: number;
  rs_estimate: number;
  /** Average of RS and SPA. */
  mixed_estimate: number;
  /** ±1 test (calibrated HCF-COM); null = too few values to measure. */
  matching_ratio: number | null;
}

/** Steganography engine 2, Statistical <-> backend/app/services/forensics/stego_stats.py.
 *  A second opinion: its findings are INFO and never change the score yet. */
export interface StegoStatsResult {
  applicable: boolean;
  channels: ChannelStats[];
  spa_estimate: number;
  mixed_estimate: number;
  matching_ratio: number | null;
  findings: Finding[];
}

/** One PNG chunk or JPEG segment (stego_structure.py). */
export interface StructureBlock {
  /** "IHDR", "IDAT" ... / "APP1", "DQT", "SOS", "EOI" ... */
  kind: string;
  /** What it is, e.g. "EXIF", "unknown chunk", "" */
  name: string;
  offset: number;
  size: number;
  known: boolean;
  /** PNG only; null for JPEG. */
  crc_ok: boolean | null;
}

/** The start of another file found inside this one (carving). */
export interface CarvedFile {
  kind: string;
  offset: number;
  where: "inside the image data" | "between blocks" | "after the end of the image";
}

/** Steganography engine 3, Structure <-> backend/app/services/forensics/stego_structure.py. */
export interface StegoStructureResult {
  /** PNG and JPEG only. */
  applicable: boolean;
  file_type: "PNG" | "JPEG" | "";
  blocks: StructureBlock[];
  image_end: number | null;
  bytes_after_end: number;
  /** JPEG: bytes between segments. */
  gap_bytes: number;
  bad_crc: string[];
  unknown_blocks: string[];
  carved: CarvedFile[];
  findings: Finding[];
}

/** Steganography engine 4, Frequency <-> backend/app/services/forensics/stego_frequency.py (JPEG only). */
export interface StegoFrequencyResult {
  applicable: boolean;
  /** Why not, for a JPEG that could not be tested (null for other formats). */
  reason: string | null;
  blocks_tested: number;
  /** Mean distance of the read-back numbers to whole numbers. */
  residual: number | null;
  /** Largest part from the start with equalised pairs (JSteg), 0-1. */
  jsteg_share: number;
  /** Chi-square p of each growing part (5 % ... 100 %). */
  jsteg_curve: number[];
  /** F5 calibration estimate: shown only, never scored. */
  f5_estimate: number | null;
  findings: Finding[];
}

/** One hidden piece and what it is (stego_payload.py). */
export interface PayloadPiece {
  /** "after the end", "between JPEG blocks", "carved file (...)", "unknown PNG chunk", "lowest pixel bits (...)" */
  source: string;
  /** Byte position in the file; null for pixel bits. */
  offset: number | null;
  size: number;
  /** A file type, "program code", "text", "encrypted or compressed data", "padding" or "binary data". */
  kind: string;
  /** Bits per byte, 0-8. */
  entropy: number;
  printable: number;
  code: string | null;
  /** Untrusted text from the file: shown as plain text only. */
  preview: string;
}

/** Steganography engine 5, Payload <-> backend/app/services/forensics/stego_payload.py. */
export interface StegoPayloadResult {
  pieces: PayloadPiece[];
  findings: Finding[];
}

/** One odd (or known normal) value inside a metadata field (stego_metadata.py). */
export interface MetadataHit {
  /** "EXIF", "XMP", "IPTC", "JPEG comment" or "PNG text". */
  source: string;
  /** Field name, e.g. "ImageDescription", "dc:description", "Comment". */
  field: string;
  /** "base64 block", "hex block", "random text", "text after NUL", "oversize field" or "binary data". */
  issue: string;
  /** Characters / bytes of the block (or of the whole value). */
  size: number;
  severity: Severity;
  /** Normal encoded data an app keeps on purpose (Google depth map ...). */
  known: boolean;
  /** A file or script the Hidden files check already reports. */
  already_reported: boolean;
  /** What the block decodes to. */
  decoded: PayloadPiece | null;
  /** Untrusted text from the file: shown as plain text only. */
  preview: string;
}

/** Steganography engine 6, Metadata <-> backend/app/services/forensics/stego_metadata.py. */
export interface StegoMetadataResult {
  fields_checked: number;
  /** Places that had metadata: "EXIF", "XMP", ... */
  sources: string[];
  hits: MetadataHit[];
  findings: Finding[];
}

/** Phase 2 hidden-pixels tool <-> backend/app/services/forensics/hidden_pixels.py. */
export interface HiddenPixelsResult {
  /** false for JPEG and other images without an alpha channel. */
  has_transparency: boolean;
  transparent_pixels: number;
  /** 0.0 - 1.0 of the image that is fully invisible. */
  transparent_share: number;
  /** The plain colour most invisible pixels use, e.g. [0, 0, 0]. */
  fill_colour: [number, number, number] | null;
  distinct_colours: number;
  hidden_content: boolean;
  /** Image with transparency switched off, as a PNG data URL. Only when content was found. */
  revealed_image: string | null;
  /** The "hidden-pixel view", for EVERY image: visible pixels faded over a
   *  checkerboard, invisible pixels in full colour. PNG data URL. */
  pixel_map: string | null;
  findings: Finding[];
}

/** Everything we found out about one image. */
/**
 * The phone lookup (services/device/phone_lookup.py): which phone or camera
 * the EXIF make/model is, from Google Gemini's OWN knowledge (no web search).
 * Only the make/model text was sent. Untrusted AI text: plain text only.
 * A description, never evidence: it does not change the score.
 */
export interface DeviceInfo {
  /** found / unknown (AI does not know it) / busy (daily or Google limit) /
   *  unavailable / disabled (switched off or no key) / skipped (no model in the EXIF) */
  status: "found" | "unknown" | "busy" | "unavailable" | "disabled" | "skipped";
  /** What was sent, cleaned: "OPPO", "CPH1809". */
  make: string | null;
  model: string | null;
  /** The name people know: "OPPO A5". */
  device_name: string | null;
  /** "2018", "2018-07" or "2018-07-10". */
  launch_date: string | null;
  /** The newest software it got: "ColorOS 6.0 (Android 9.0)". */
  latest_software: string | null;
  confidence: "low" | "medium" | "high" | null;
  /** "From the AI's own knowledge, not checked online ..." */
  note: string;
  /** Why there is no answer: from OUR server, safe to show. */
  reason: string | null;
  source: string;
  is_ai_answer: boolean;
}

// ---------------------------------------------------------------------------
// Phase 5c: device facts - no AI, no guessing (services/device/*.py).
// Descriptions only: they never change the score.
// ---------------------------------------------------------------------------

/** The software version the photo's OWN Software tag states (software_version.py). */
export interface OsVersion {
  os: "ios" | "ipados" | "android";
  /** "17.2.1" */
  version: string;
  /** "17": the release line endoflife.date and NVD use. */
  major: string;
  /** The Software tag as found, cut short. */
  raw: string;
  source: string;
}

/** What endoflife.date says about one phone model or one OS version (eol.py). */
export interface SupportEntry {
  /** endoflife.date list name: "iphone", "ios", "pixel" ... */
  product: string;
  /** "iPhone XR", "iOS 17" */
  name: string;
  release_date: string | null;
  security_updates: "yes" | "ended" | "unknown";
  /** Last day of security updates, past or future ("2026-04-22"). */
  security_until: string | null;
  /** No more NEW versions (only fixes), when known. */
  upgrades_ended: boolean | null;
  upgrades_until: string | null;
  /** Newest version of this line: "17.7.7". */
  latest_version: string | null;
  latest_date: string | null;
  /** What the photo says: "17.2.1". */
  photo_version: string | null;
  behind_latest: boolean | null;
  /** https://endoflife.date/iphone */
  page_url: string;
}

export interface SupportInfo {
  /** found / none (not on the lists) / unavailable / skipped (nothing to
   *  check) / disabled (switched off on this server) */
  status: "found" | "none" | "unavailable" | "skipped" | "disabled";
  device: SupportEntry | null;
  software: SupportEntry | null;
  /** Why a part is missing: from OUR server, safe to show. */
  reason: string | null;
  note: string;
  source: string;
}

export type CveSeverity = "critical" | "high" | "medium" | "low" | "unknown";

/** One known security bug (cves.py). Texts come from NVD: plain text only. */
export interface CveItem {
  /** "CVE-2024-23222" */
  id: string;
  severity: CveSeverity;
  /** CVSS base score 0-10. */
  score: number | null;
  published: string | null;
  /** The first version without it ("17.3"), if NVD says. */
  fixed_in: string | null;
  /** On CISA's Known Exploited Vulnerabilities list. */
  exploited: boolean;
  exploited_since: string | null;
  summary: string | null;
  /** https://nvd.nist.gov/vuln/detail/CVE-... */
  url: string;
}

/** Known bugs in the photo's software version (NVD + CISA, cves.py). */
export interface CveReport {
  /** found / none / busy (NVD's limit) / unavailable / skipped (no version
   *  in the photo) / disabled */
  status: "found" | "none" | "busy" | "unavailable" | "skipped" | "disabled";
  os: string | null;
  /** As asked from NVD: "17.2.1", Android "13.0". */
  version: string | null;
  total: number;
  /** critical / high / medium / low / unknown -> count */
  by_severity: Partial<Record<CveSeverity, number>>;
  exploited_count: number;
  /** Every exploited bug (up to 50), newest first. */
  exploited: CveItem[];
  /** The most severe of the rest (up to 10). */
  top: CveItem[];
  reason: string | null;
  note: string;
  source: string;
}

/** One bug from OUR list, explained by Gemini (vuln_explain.py). */
export interface ExplainedBug {
  /** "CVE-2024-23222": always one we sent (invented ids are dropped). */
  id: string;
  /** The AI's plain-words sentence (plain text). */
  what_it_means: string;
  /** From NVD, not the AI. */
  severity: CveSeverity;
  /** On CISA's list (ours, not the AI's). */
  exploited: boolean;
  fixed_in: string | null;
  url: string;
}

/** Gemini's plain-words explanation of an OLD phone's known bugs. */
export interface VulnExplanation {
  /** found / busy (daily limit or 429) / unavailable / disabled (no Gemini
   *  key) / skipped (new phone, or no bug list) */
  status: "found" | "busy" | "unavailable" | "disabled" | "skipped";
  phone: string | null;
  software: string | null;
  summary: string | null;
  /** Bugs used in real attacks first. */
  bugs: ExplainedBug[];
  advice: string | null;
  reason: string | null;
  note: string;
  source: string;
  is_ai_answer: boolean;
}

export interface ServiceClue {
  service: string;
  kind: string;
  /** "strong" names the app; "weak" only fits a pattern. */
  strength: "strong" | "weak";
  text: string;
}

export interface ServiceTracesResult {
  service: string | null;
  possible: string[];
  saved_on: string | null;
  clues: ServiceClue[];
  findings: Finding[];
}

/** The IPTC block: captions, credits, place (backend iptc_icc.py). */
export interface IptcResult {
  present: boolean;
  /** label -> text, in a fixed order ("Title", "Caption", "Keywords" ...). */
  fields: Record<string, string>;
  keywords: string[];
  authors: string[];
  copyright: string | null;
  program: string | null;
  findings: Finding[];
}

/** The ICC colour profile (backend iptc_icc.py). */
export interface IccResult {
  present: boolean;
  readable: boolean;
  size: number;
  description: string | null;
  copyright: string | null;
  made_by: string | null;
  device_maker: string | null;
  device_model: string | null;
  cmm: string | null;
  version: string | null;
  device_class: string | null;
  color_space: string | null;
  created: string | null;
  findings: Finding[];
}

/** JPEG comments and the program their signature names (backend jpeg_comment.py). */
export interface JpegCommentResult {
  comments: string[];
  program: string | null;
  /** PHP GD writes "quality = 75". */
  quality: number | null;
  findings: Finding[];
}

/** One recorded step in the Content Credentials (c2pa_check.py). */
export interface C2paAction {
  /** Plain words, e.g. "cropped". */
  action: string;
  /** e.g. "c2pa.cropped". */
  code: string;
  software: string;
  when: string;
}

/** Content Credentials (C2PA): the signed record of who made the image. */
export interface C2paResult {
  present: boolean;
  status: "none" | "valid" | "invalid" | "remote" | "unreadable";
  /** Who the certificate says signed it. NOT checked against a trust list. */
  signer: string;
  signer_org: string;
  signed_at: string;
  generator: string;
  title: string;
  source_type: string;
  source_words: string;
  ai: boolean;
  actions: C2paAction[];
  ingredients: string[];
  manifests: number;
  failures: string[];
  failure_codes: string[];
  remote_host: string;
  findings: Finding[];
}

export interface AnalysisResult {
  file: FileInfo;
  /** A JPEG copy ("data:image/jpeg;base64,...") ONLY for types most browsers
   *  cannot show (HEIC, TIFF). `null` = show the uploaded file itself. */
  preview: string | null;
  findings: Finding[];
  /** Each tool's full result. `null` = that tool did not run. */
  digest: DigestResult | null;
  metadata: MetadataResult | null;
  jpeg_quality: JpegQualityResult | null;
  /** Which app the photo passed through (WhatsApp, Facebook, Telegram ...). */
  service: ServiceTracesResult | null;
  /** Phase 4: Content Credentials (C2PA). Optional: older servers lack it. */
  c2pa?: C2paResult | null;
  ela: ElaResult | null;
  strings: StringsResult | null;
  hidden_pixels: HiddenPixelsResult | null;
  /** Phase 4: data hidden in the lowest bits. */
  stego?: StegoResult | null;
  /** Steganography engine 1 (Pixel). Optional: older servers lack it. */
  stego_pixel?: StegoPixelResult | null;
  /** Steganography engine 2 (Statistical). Optional: older servers lack it. */
  stego_stats?: StegoStatsResult | null;
  /** Steganography engine 3 (Structure). Optional: older servers lack it. */
  stego_structure?: StegoStructureResult | null;
  /** Steganography engine 4 (Frequency). Optional: older servers lack it. */
  stego_frequency?: StegoFrequencyResult | null;
  /** Steganography engine 5 (Payload). Optional: older servers lack it. */
  stego_payload?: StegoPayloadResult | null;
  /** Steganography engine 6 (Metadata). Optional: older servers lack it. */
  stego_metadata?: StegoMetadataResult | null;
  thumbnail: ThumbnailResult | null;
  noise: NoiseResult | null;
  copy_move: CopyMoveResult | null;
  jpeg_ghost: JpegGhostResult | null;
  /** Phase 7 forensic heatmap. Optional: older servers lack it. */
  heatmap?: HeatmapResult | null;
  histogram: HistogramResult | null;
  luminance_gradient: LuminanceGradientResult | null;
  pca: PcaResult | null;
  gps: GpsResult | null;
  ocr: OcrResult | null;
  /** Which phone took it (AI knowledge). Optional: older servers lack it. */
  device?: DeviceInfo | null;
  /** Phase 5c facts. Optional: older servers lack them. */
  device_software?: OsVersion | null;
  device_support?: SupportInfo | null;
  device_cves?: CveReport | null;
  /** Gemini explains the bugs of an OLD phone. Optional: older servers lack it. */
  device_vulns?: VulnExplanation | null;
  /** 0 = nothing suspicious ... 100 = very dangerous. */
  risk_score: number;
  verdict: Verdict;
  /** One sentence explaining the verdict (scoring.py). `null` = not scored. */
  verdict_summary: string | null;
  /** The 1-3 finding titles that decided the verdict, strongest first.
   *  Empty for "authentic". */
  verdict_reasons: string[];
  /** Section scores + confidence (score engine). Optional: older servers lack it. */
  score_breakdown?: ScoreBreakdown | null;
  /** ISO date-time text in UTC, e.g. "2026-12-02T16:38:03.774446Z".
   *  It arrives as text; use `new Date(result.analyzed_at)` to get a Date. */
  analyzed_at: string;
}

/** One Σ section of the score engine (Layer 1, sections.py). */
export interface SectionScore {
  /** "file_metadata" | "location" | "provenance" | "edits" | "hidden_data"
   *  | "steganography" | "lookups" | "other" */
  id: string;
  /** Shown to people, e.g. "Edit detection". */
  name: string;
  /** 0-100: how worried this section alone is. */
  score: number;
  points: number;
  /** Share of the section's built tools that ran (0-1); null = unknown. */
  coverage: number | null;
  tools_ran: string[];
  /** Tools built in this section. 0 = none built yet (e.g. "lookups"). */
  tools_total: number;
  evidence_count: number;
  /** Its strongest findings, at most 3. */
  reasons: string[];
}

export type ConfidenceLevel = "high" | "medium" | "low";

/** How the score was made, and how far to trust it (combiner.py).
 *  The confidence never changes the verdict. */
export interface ScoreBreakdown {
  sections: SectionScore[];
  /** Section id -> weight. All 1.0 until tuned on labelled images. */
  weights: Record<string, number>;
  points: number;
  score: number;
  /** 0-1: how much this file lets the tools see. */
  reliability: number;
  /** Why reliability went down, in plain words. */
  reliability_notes: string[];
  /** 0-1 share of tools that ran; null = unknown. */
  coverage: number | null;
  /** 0-1: do the sections point the same way? */
  agreement: number;
  confidence: number;
  confidence_level: ConfidenceLevel;
  /** Points added because 2+ tools with findings agree on one spot of the
   *  picture (forensic heatmap). 0 = none. Optional: older servers lack it. */
  region_boost?: number;
  /** Why, in plain words, e.g. "JPEG ghost and noise point at the same area
   *  of the picture". */
  region_boost_note?: string | null;
}

/** Error body FastAPI sends for 400 / 413 / 415 / 429 responses. */
export interface ApiError {
  detail: string;
}
