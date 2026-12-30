# Demo walkthrough and verification checks

Use the **Demo identity** selector to switch people. The hosted demo saves actions across visits. Use a [fresh local run](../README.md#run-locally) to replay the original sample states.

## 1. Review and submit from one account

1. As **Alex**, open **My reviews** and select **Data Platform · Monthly roster**. Review the roster and approve the evidence. The request closes after one review.
2. Still as Alex, open **My submissions** and select **Orchid Health · December renewal**. Select **Use the bundled December evidence** or upload the [Orchid renewal fixture](../fixtures/orchid-december-renewal.txt).
3. Check **Northstar Systems** to see a separate overdue submission in the same account.

## 2. Flag a submission, get it corrected, and sign off

1. As **Priya**, open **Willow Labs · December renewal**. The coverage check shows December expected, November found, and the source line. Choose **Flag and escalate**.
2. As **Sam**, open Willow Labs and choose **Request changes**. Ask for the December file and set a future due date. The risk stays open in **Follow-ups**.
3. As **Alex**, choose **Upload corrected evidence** and select **Use the bundled December evidence**. You can also upload the [December correction fixture](../fixtures/willow-december-renewal.txt).
4. As **Priya**, confirm that version two shows **Covers required period**. Choose **Approve and send to Sam**.
5. As **Sam**, choose **Approve evidence**. The open risk clears. **Previous versions** and **Activity history** show both uploads and the decisions.

**Harbor Medical** starts in second review. **Northstar Systems** starts overdue. Use them to see the two kinds of work tracked in **Follow-ups**.

## 3. Reuse a check with different approval paths

1. As **Dana**, open **Checks** and edit **Vendor renewal evidence**. Set the rule to **If high impact or flagged**.
2. Issue a standard request and a high-impact request from that check. Give them distinct titles and due dates.
3. As **Alex**, upload the [December renewal fixture](../fixtures/willow-december-renewal.txt) to both.
4. As **Priya**, approve both requests. The standard request closes. The high-impact request goes to **Sam** for a second approval.

Template changes apply to newly issued requests. Existing requests keep the settings they were issued with.

## Run the automated checks

From the repository root:

```sh
python3 -m unittest discover -s tests -v
node --test tests/period_check.test.mjs
```

The Python suite starts a temporary app instance and checks role permissions, attachment access, routing, the correction loop, retained request settings, and stale decisions. The Node.js checks cover the coverage rule for matching, incorrect, partial, missing, and ambiguous dates.

Manual checks included the three browser scenarios above, opening the guide on desktop and mobile, and uploading a screenshot, PDF receipt, and audit log to verify each could be reviewed and downloaded.

## Hosted verification

The Railway service runs the repository’s Dockerfile. It uses `PORT`, a persistent volume at `/data`, and the `EVIDENCE_DEMO_PASSWORD` service secret. The health endpoint is `/healthz`.

The deployed release was checked for its passcode prompt, four demo identities, Dana-only **Checks**, the **Demo guide** popup, Willow Labs history, and the spreadsheet download. [Open the hosted demo](https://evidence-desk-production-a4277af6.up.railway.app/).
