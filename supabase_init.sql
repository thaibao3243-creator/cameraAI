-- Create Tables for Smart-Cam AI Platform

-- 1. Users Table
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    hashed_password TEXT NOT NULL,
    tier TEXT CHECK (tier IN ('free', 'pro', 'enterprise')) DEFAULT 'free',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 2. API Keys Table
CREATE TABLE IF NOT EXISTS api_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE NOT NULL,
    key_hash TEXT UNIQUE NOT NULL, -- Store SHA-256 hash
    prefix TEXT NOT NULL,          -- e.g., 'sc_live_'
    is_active BOOLEAN DEFAULT TRUE,
    daily_quota INTEGER DEFAULT 200,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 3. Cameras Table
CREATE TABLE IF NOT EXISTS cameras (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE NOT NULL,
    name TEXT NOT NULL,
    roi_polygon JSONB NOT NULL, -- Normalized [0.0 - 1.0] coordinates
    sensitivity FLOAT DEFAULT 0.7,
    cooldown_seconds INTEGER DEFAULT 15,
    active_hours JSONB, -- Optional schedule: {"start": "22:00", "end": "06:00"}
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 4. Events Table
CREATE TABLE IF NOT EXISTS events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    camera_id UUID REFERENCES cameras(id) ON DELETE CASCADE NOT NULL,
    threat_level TEXT CHECK (threat_level IN ('NONE', 'LOW', 'MEDIUM', 'HIGH')) NOT NULL,
    detected_objects JSONB,
    action_summary TEXT,
    is_intrusion BOOLEAN DEFAULT FALSE,
    confidence FLOAT,
    provider_used TEXT,
    latency_ms INTEGER,
    grid_image_url TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 5. Webhooks Table
CREATE TABLE IF NOT EXISTS webhooks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE NOT NULL,
    target_url TEXT NOT NULL,
    secret_token TEXT NOT NULL,
    min_threat_level TEXT CHECK (min_threat_level IN ('LOW', 'MEDIUM', 'HIGH')) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_events_created_at ON events(created_at);
CREATE INDEX IF NOT EXISTS idx_api_keys_key_hash ON api_keys(key_hash);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
