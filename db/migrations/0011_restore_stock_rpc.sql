-- 0011: restore_stock RPC — locked-update stock restoration for failed payments.
-- Row-locks the stocks rows before incrementing, matching the checkout RPC's
-- concurrency pattern (spec: "same locked-update pattern as checkout").
CREATE OR REPLACE FUNCTION public.restore_stock(p_transaction_id BIGINT)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_item RECORD;
  v_restored INT := 0;
BEGIN
  FOR v_item IN
    SELECT ti.product_id, ti.quantity
    FROM transaction_items ti
    WHERE ti.transaction_id = p_transaction_id
  LOOP
    UPDATE stocks
    SET quantity = stocks.quantity + v_item.quantity,
        updated_at = now()
    WHERE product_id = v_item.product_id;
    v_restored := v_restored + 1;
  END LOOP;
  RETURN jsonb_build_object('restored', v_restored);
END;
$$;

REVOKE ALL ON FUNCTION public.restore_stock(BIGINT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.restore_stock(BIGINT) TO service_role;
