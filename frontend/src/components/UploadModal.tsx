/**
 * UploadModal — Modal for uploading PDF/TXT or pasting contract text.
 *
 * Features:
 *   - File picker/dropzone calling extractPdf API
 *   - Direct text paste mode
 *   - Jurisdiction selector
 *   - "Verify Contract" button calling /api/analyze
 *   - Clean error display inside modal
 */

import React, { useState, useCallback } from 'react';
import { extractPdf } from '../api/client';
import type { Jurisdiction, Clause } from '../types';

interface UploadModalProps {
  isOpen: boolean;
  onClose: () => void;
  onExtracted: (text: string, jurisdiction: Jurisdiction) => void;
  onPasted: (text: string, jurisdiction: Jurisdiction) => void;
  defaultJurisdiction: Jurisdiction;
}

const JURISDICTIONS: { value: Jurisdiction; label: string }[] = [
  { value: 'INDIA', label: 'India' },
  { value: 'US_CA', label: 'US / CA' },
  { value: 'INTERNAL', label: 'Internal' },
];

export const UploadModal: React.FC<UploadModalProps> = ({
  isOpen,
  onClose,
  onExtracted,
  onPasted,
  defaultJurisdiction,
}) => {
  const [mode, setMode] = useState<'upload' | 'paste'>('upload');
  const [jurisdiction, setJurisdiction] = useState(defaultJurisdiction);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [extractedText, setExtractedText] = useState<string>('');
  const [textValue, setTextValue] = useState('');
  const [extracting, setExtracting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleFileSelect = useCallback(async (file: File) => {
    setError(null);
    setExtracting(true);
    setSelectedFile(file);

    try {
      const result = await extractPdf(file);
      setExtractedText(result.text);
      setMode('upload');
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to extract text';
      setError(msg);
      setExtractedText('');
    } finally {
      setExtracting(false);
    }
  }, []);

  const handleDrop = useCallback(
    (e: React.DragEvent<HTMLDivElement>) => {
      e.preventDefault();
      e.stopPropagation();
      if (e.dataTransfer.files && e.dataTransfer.files[0]) {
        const file = e.dataTransfer.files[0];
        handleFileSelect(file);
      }
    },
    [handleFileSelect]
  );

  const handleBrowse = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      handleFileSelect(e.target.files[0]);
    }
  }, [handleFileSelect]);

  const handleVerify = useCallback(() => {
    const text = mode === 'upload' ? extractedText : textValue;
    if (!text.trim()) {
      setError('No contract text to verify.');
      return;
    }
    onExtracted(text, jurisdiction);
    onClose();
  }, [mode, extractedText, textValue, jurisdiction, onExtracted, onClose]);

  const handleReset = useCallback(() => {
    setMode('upload');
    setSelectedFile(null);
    setExtractedText('');
    setTextValue('');
    setError(null);
  }, []);

  const formatBytes = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title">Upload or Paste Contract</div>
          <button className="modal-close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>

        <div className="modal-body">
          {/* Mode toggle */}
          <div style={{ display: 'flex', gap: 8, marginBottom: 16 }}>
            <button
              className={`btn ${mode === 'upload' ? 'btn-primary' : ''}`}
              onClick={() => setMode('upload')}
            >
              PDF / TXT
            </button>
            <button
              className={`btn ${mode === 'paste' ? 'btn-primary' : ''}`}
              onClick={() => setMode('paste')}
            >
              Paste Text
            </button>
          </div>

          {/* Jurisdiction selector */}
          <div className="section">
            <div className="section-title">Jurisdiction</div>
            <div className="modal-juri">
              {JURISDICTIONS.map((j) => (
                <button
                  key={j.value}
                  className={`juri-btn ${jurisdiction === j.value ? 'active' : ''}`}
                  onClick={() => setJurisdiction(j.value)}
                >
                  {j.label}
                </button>
              ))}
            </div>
          </div>

          {/* Error banner */}
          {error && (
            <div
              style={{
                background: 'rgba(244,63,94,0.08)',
                border: '1px solid rgba(244,63,94,0.3)',
                borderRadius: 6,
                padding: 10,
                marginBottom: 12,
                fontSize: '0.75rem',
                color: '#fca5a5',
              }}
            >
              {error}
            </div>
          )}

          {/* UPLOAD MODE */}
          {mode === 'upload' && (
            <div className="section">
              <div className="section-title">Select File (.pdf or .txt)</div>

              {!selectedFile ? (
                <div
                  className="dropzone"
                  onDragOver={(e) => { e.preventDefault(); }}
                  onDrop={handleDrop}
                  onClick={() => document.getElementById('file-input')?.click()}
                >
                  <div className="dropzone-label">
                    Drag & drop file or click to browse
                  </div>
                  <div className="dropzone-sub">
                    Supports .pdf and .txt files
                  </div>
                  <input
                    id="file-input"
                    type="file"
                    accept=".pdf,.txt"
                    style={{ display: 'none' }}
                    onChange={handleBrowse}
                  />
                </div>
              ) : (
                <div
                  className="dropzone"
                  onClick={() => setSelectedFile(null)}
                  style={{ cursor: 'pointer' }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span style={{ fontSize: '1.2rem' }}>📄</span>
                    <div>
                      <div style={{ fontWeight: 600, color: '#e2e8f0' }}>
                        {selectedFile.name}
                      </div>
                      <div style={{ fontSize: '0.7rem', color: '#94a3b8' }}>
                        {formatBytes(selectedFile.size)} • Click to remove
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* Extract preview */}
              {extractedText && (
                <div className="extract-preview">
                  <h4>Extracted Preview</h4>
                  <div className="extract-preview-text">
                    {extractedText.slice(0, 500)}
                    {extractedText.length > 500 ? '...' : ''}
                  </div>
                </div>
              )}

              {selectedFile && !error && (
                <button
                  className="btn btn-primary"
                  style={{ width: '100%', marginTop: 12 }}
                  onClick={handleVerify}
                  disabled={extracting}
                >
                  {extracting ? 'Extracting…' : 'Verify Contract'}
                </button>
              )}

              {selectedFile && (
                <button
                  className="btn"
                  style={{ width: '100%', marginTop: 8 }}
                  onClick={handleReset}
                >
                  Start Over
                </button>
              )}
            </div>
          )}

          {/* PASTE MODE */}
          {mode === 'paste' && (
            <div className="section">
              <div className="section-title">Paste Contract Text</div>
              <textarea
                className="paste-area"
                placeholder="Paste your contract text here…"
                value={textValue}
                onChange={(e) => setTextValue(e.target.value)}
                rows={10}
              />

              <button
                className="btn btn-primary"
                style={{ width: '100%' }}
                onClick={handleVerify}
                disabled={!textValue.trim()}
              >
                Verify Contract
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
