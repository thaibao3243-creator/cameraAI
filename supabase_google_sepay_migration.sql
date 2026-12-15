-- Migration: Hỗ trợ Login by Google (auth_provider) và SePay Webhook Idempotency (external_tx_id)
-- Hãy chạy file SQL này trong Supabase SQL Editor!

ALTER TABLE public.users
ADD COLUMN IF NOT EXISTS auth_provider TEXT DEFAULT 'email';

ALTER TABLE public.transactions
ADD COLUMN IF NOT EXISTS external_tx_id TEXT UNIQUE;

CREATE INDEX IF NOT EXISTS idx_transactions_payment_ref ON public.transactions(payment_ref);
