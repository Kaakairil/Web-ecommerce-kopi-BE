-- 0015: fix checkout_transaction — SET search_path TO '' means unqualified
-- table refs don't resolve (relation "transactions" does not exist).
-- Qualify every table with public.
CREATE OR REPLACE FUNCTION public.checkout_transaction(payload jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
DECLARE
  v_user_id        INT;
  v_idem_key       TEXT;
  v_cart           RECORD;
  v_item           RECORD;
  v_product        RECORD;
  v_stock          RECORD;
  v_subtotal       NUMERIC := 0;
  v_item_count     BIGINT := 0;
  v_shipping_fee   NUMERIC := 0;
  v_total          NUMERIC := 0;
  v_transaction_id BIGINT;
  v_code           TEXT;
  v_existing       public.transactions%ROWTYPE;
BEGIN
  v_user_id  := (payload->>'user_id')::INT;
  v_idem_key := payload->>'idempotency_key';

  IF v_idem_key IS NOT NULL THEN
    -- Serialize concurrent requests for this user's key before checking replay.
    PERFORM pg_advisory_xact_lock(hashtextextended(v_user_id::TEXT || ':' || v_idem_key, 0));
    SELECT * INTO v_existing FROM public.transactions
    WHERE user_id = v_user_id AND idempotency_key = v_idem_key;
    IF FOUND THEN
      RETURN jsonb_build_object(
        'ok', true,
        'idempotent_replay', true,
        'shipping_fee', v_existing.total_amount - COALESCE((
          SELECT SUM(ti.subtotal) FROM public.transaction_items ti
          WHERE ti.transaction_id = v_existing.id
        ), 0),
        'item_count', COALESCE((
          SELECT SUM(ti.quantity) FROM public.transaction_items ti
          WHERE ti.transaction_id = v_existing.id
        ), 0),
        'transaction', to_jsonb(v_existing)
      );
    END IF;
  END IF;

  SELECT * INTO v_cart FROM public.carts WHERE user_id = v_user_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'error', 'EMPTY_CART');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.cart_items WHERE cart_id = v_cart.id) THEN
    RETURN jsonb_build_object('ok', false, 'error', 'EMPTY_CART');
  END IF;

  FOR v_item IN
    SELECT ci.product_id, ci.quantity FROM public.cart_items ci WHERE ci.cart_id = v_cart.id
  LOOP
    SELECT * INTO v_product FROM public.products WHERE id = v_item.product_id;
    IF NOT FOUND OR v_product.is_available IS NOT TRUE THEN
      RETURN jsonb_build_object('ok', false, 'error', 'PRODUCT_UNAVAILABLE',
                                'product', v_product.name);
    END IF;
    SELECT * INTO v_stock FROM public.stocks WHERE product_id = v_item.product_id FOR UPDATE;
    IF NOT FOUND OR v_stock.quantity < v_item.quantity THEN
      RETURN jsonb_build_object('ok', false, 'error', 'INSUFFICIENT_STOCK',
                                'product', v_product.name,
                                'available', COALESCE(v_stock.quantity, 0));
    END IF;
    v_subtotal := v_subtotal + (v_product.price * v_item.quantity);
    v_item_count := v_item_count + v_item.quantity;
  END LOOP;

  IF v_subtotal < 250000 THEN
    v_shipping_fee := 15000;
  END IF;
  v_total := v_subtotal + v_shipping_fee;
  v_code := 'TRX-' || to_char(now() AT TIME ZONE 'UTC', 'YYYYMMDD') || '-' ||
            upper(substr(md5(random()::text || clock_timestamp()::text), 1, 6));

  INSERT INTO public.transactions
    (transaction_code, user_id, total_amount, status, payment_method,
     shipping_address, notes, idempotency_key, created_at, updated_at)
  VALUES
    (v_code, v_user_id, v_total, 'pending',
     COALESCE(payload->>'payment_method', 'Bank Transfer'),
     COALESCE(payload->>'shipping_address', ''),
     COALESCE(payload->>'notes', ''), v_idem_key, now(), now())
  RETURNING id INTO v_transaction_id;

  FOR v_item IN
    SELECT ci.product_id, ci.quantity FROM public.cart_items ci WHERE ci.cart_id = v_cart.id
  LOOP
    SELECT * INTO v_product FROM public.products WHERE id = v_item.product_id;
    UPDATE public.stocks SET quantity = quantity - v_item.quantity, updated_at = now()
    WHERE product_id = v_item.product_id;
    INSERT INTO public.transaction_items
      (transaction_id, product_id, quantity, price, subtotal, created_at)
    VALUES
      (v_transaction_id, v_item.product_id, v_item.quantity,
       v_product.price, v_product.price * v_item.quantity, now());
  END LOOP;

  INSERT INTO public.events (event_type, payload, status, created_at)
  VALUES ('order.created',
          jsonb_build_object('transaction_id', v_transaction_id,
                             'transaction_code', v_code,
                             'user_id', v_user_id,
                             'total_amount', v_total),
          'pending', now());
  DELETE FROM public.cart_items WHERE cart_id = v_cart.id;

  RETURN jsonb_build_object(
    'ok', true,
    'shipping_fee', v_shipping_fee,
    'item_count', v_item_count,
    'transaction', to_jsonb(
      (SELECT t FROM public.transactions t WHERE t.id = v_transaction_id))
  );
END;
$function$;
