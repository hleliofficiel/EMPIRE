# Payments and reconciliation

The system supports Stripe and PayPal. Start in test mode. Revenue is counted
only after the provider confirms a payment by signed webhook.

## Stripe (recommended)

1. Create an account at https://dashboard.stripe.com and stay in **Test mode**.
2. Developers → API keys: copy the secret key into `STRIPE_SECRET_KEY` and the
   publishable key into `STRIPE_PUBLISHABLE_KEY`.
3. Developers → Webhooks → Add endpoint:
   - URL: `https://your-domain.com/api/payments/webhooks/stripe`
   - Events: `checkout.session.completed`
4. Copy the signing secret (`whsec_...`) into `STRIPE_WEBHOOK_SECRET`.
5. Restart: `docker compose up -d api worker`.

The webhook checks the signature with HMAC-SHA256 and a 5 minute tolerance,
rejects amount mismatches, and ignores duplicate event ids. A confirmed event:

- marks the order `paid`,
- writes a `payments` row with status `confirmed` and the provider fee,
- writes an audit entry,
- sends you a Telegram message.

Test the flow:

```bash
stripe login
stripe listen --forward-to https://your-domain.com/api/payments/webhooks/stripe
# then buy a product through the customer portal in test mode
stripe trigger checkout.session.completed
```

In the dashboard, Finance → Payments shows the row. Press **Settle** only after
the money appears in your business bank account. Until then it stays `confirmed`.

## PayPal

1. Create a Business account and open https://developer.paypal.com.
2. Create a REST app in **Sandbox** and copy the client id and secret.
3. Set `PAYPAL_CLIENT_ID`, `PAYPAL_CLIENT_SECRET`, `PAYPAL_MODE=sandbox`.
4. Add a webhook for `PAYMENT.CAPTURE.COMPLETED` pointing to
   `https://your-domain.com/api/payments/webhooks/paypal`.
5. Verify webhook signatures in the PayPal dashboard. The endpoint refuses
   events when PayPal is not configured.

Switch `PAYPAL_MODE=live` only when you are ready for real money.

## Order and invoice flow

1. Customer registers in the portal.
2. Customer creates an order for a product (status `pending`).
3. Customer presses Pay. The API creates a provider checkout session and returns
   the provider URL.
4. The provider sends a signed webhook. The payment becomes `confirmed`.
5. You reconcile with the bank and press Settle. The payment becomes `settled`.

## Refunds

Refunds are owner-only through `payments.refund(...)` in the API layer
(`/api/finance` does not expose a public refund button yet). A refund reduces the
refunded amount, restores the order status when fully refunded, and writes an
audit entry. Refunds reduce net profit immediately.

## Profit and withdrawals

- Gross revenue − refunds − fees − operating − AI − infrastructure − taxes = net profit.
- The owner-approved policy splits net profit into owner, reserve, reinvest and innovation.
- `distributable_to_owner` = recorded owner allocations − withdrawal requests − paid withdrawals.
- A withdrawal is a request. The system never moves money.
- You transfer from the business account, then confirm with
  `/confirm_withdrawal <id>` or the dashboard button.

## Legal notes

- The owner is the merchant of record and the account holder.
- Agents never create accounts with invented identities or bypass verification.
- Taxes are your responsibility. Set `TAX_RATE_PCT` so the system reserves an amount.
- Keep provider terms, refund policy and customer data handling compliant with
  your local law.
