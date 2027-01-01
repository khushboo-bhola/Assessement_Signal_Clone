import { test, expect, type Locator, type Page } from "@playwright/test";

const testPIN = "493827";
const phoneHeading = "Sign in with your phone number";
const fixtures = {
  alice: "+12025550101",
  bob: "+12025550102",
  maya: "+12025550103",
  david: "+12025550104",
  elena: "+12025550105",
};

async function submitDemoAuth(page: Page, button: Locator, endpoint: string) {
  const submit = () =>
    Promise.all([
      page.waitForResponse(
        (response) =>
          response.url().endsWith(`/api/auth/${endpoint}`) &&
          response.request().method() === "POST",
      ),
      button.click(),
    ]).then(([response]) => response);
  let response = await submit();
  const retryAfter = Number(response.headers()["retry-after"]);
  if (response.status() === 429 && retryAfter > 0 && retryAfter <= 60) {
    // All local browser sessions share the backend's per-IP request budget.
    await new Promise((resolve) => setTimeout(resolve, retryAfter * 1000));
    response = await submit();
  }
  expect(response.ok(), `POST /api/auth/${endpoint}: ${response.status()}`).toBe(true);
}

async function enterDemoCode(page: Page, phone: string) {
  await page.getByLabel("Phone number", { exact: true }).fill(phone);
  await submitDemoAuth(
    page,
    page.getByRole("button", { name: "Continue", exact: true }),
    "demo-otp/request",
  );
  await page.getByLabel("Verification code").fill("123456");
  await submitDemoAuth(
    page,
    page.getByRole("button", { name: "Verify code" }),
    "demo-otp",
  );
}

async function verifyPin(page: Page) {
  await page.getByLabel("Signal PIN", { exact: true }).fill(testPIN);
  await submitDemoAuth(
    page,
    page.getByRole("button", { name: "Verify PIN", exact: true }),
    "demo-pin",
  );
}

async function demoLogin(page: Page, account: keyof typeof fixtures) {
  await page.goto("/");
  const conversations = page.waitForResponse((response) =>
    response.url().endsWith("/api/conversations"),
  );
  await enterDemoCode(page, fixtures[account]);
  await verifyPin(page);
  expect((await conversations).ok()).toBe(true);
  await expect(page.getByRole("heading", { name: "Chats" })).toBeVisible();
  await expect(page.getByText("Reconnecting...")).toHaveCount(0);
}

async function createPin(page: Page) {
  await page.getByLabel("Signal PIN", { exact: true }).fill(testPIN);
  await page.getByLabel("Confirm PIN").fill(testPIN);
  await page.getByRole("button", { name: "Create PIN", exact: true }).click();
}

test("live reactions, quoted replies, timers and layered shortcuts", async ({
  page,
  browser,
}) => {
  test.setTimeout(120_000);
  const bob = await browser.newPage();
  const row = (tab: Page, content: string) =>
    tab
      .locator("[data-message-id]")
      .filter({ has: tab.getByText(content, { exact: true }) });
  const composer = (tab: Page) =>
    tab.getByRole("textbox", { name: "Message", exact: true });
  try {
    await page.clock.install();
    await demoLogin(page, "alice");
    await demoLogin(bob, "bob");
    await page.getByRole("button", { name: /^Bob Rivera/ }).click();
    await bob.getByRole("button", { name: /^Alice Chen/ }).click();
    await composer(bob).fill("A message for the quote");
    await composer(bob).press("Enter");
    const original = row(page, "A message for the quote").first();
    await original.hover();
    await original.getByRole("button", { name: "React to message" }).click();
    await original
      .getByRole("button", { name: "React ❤️", exact: true })
      .click();
    await expect(
      row(bob, "A message for the quote").getByRole("button", {
        name: "❤️ 1 reactions",
      }),
    ).toBeVisible();
    await original.getByTitle("Who reacted").click();
    await expect(
      original
        .getByRole("region", { name: "Reactions" })
        .getByText("You", { exact: true }),
    ).toBeVisible();
    await original.getByTitle("Remove your reaction").click();
    await expect(
      row(bob, "A message for the quote").getByRole("button", {
        name: "❤️ 1 reactions",
      }),
    ).toHaveCount(0);

    await original.hover();
    await original.getByRole("button", { name: "Reply to message" }).click();
    await expect(composer(page)).toBeFocused();
    await composer(page).pressSequentially("k?");
    await composer(page).press("ArrowLeft");
    await composer(page).press("Alt+ArrowUp");
    await expect(composer(page)).toHaveValue("k?");
    await expect(page.getByText("Replying to Bob Rivera")).toBeVisible();
    await page.keyboard.press("ControlOrMeta+/");
    await expect(
      page.getByRole("dialog", { name: "Keyboard shortcuts" }),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(
      page.getByRole("dialog", { name: "Keyboard shortcuts" }),
    ).toHaveCount(0);
    await expect(page.getByText("Replying to Bob Rivera")).toBeVisible();
    await composer(page).fill("A quoted response");
    await composer(page).press("Enter");
    const reply = row(page, "A quoted response");
    await expect(reply).toHaveCount(1);
    await expect(page.getByText("Replying to Bob Rivera")).toHaveCount(0);
    await expect(
      row(bob, "A quoted response").getByRole("button", {
        name: "Jump to original message",
      }),
    ).toBeVisible();
    await reply
      .getByRole("button", { name: "Jump to original message" })
      .click();
    await expect(original).toHaveClass(/ring-2/);

    await page.keyboard.press("ControlOrMeta+K");
    await expect(
      page.getByRole("textbox", { name: "Search conversations" }),
    ).toBeFocused();
    await page.keyboard.press("ControlOrMeta+Shift+N");
    await expect(
      page.getByRole("dialog", { name: /add contact/i }),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByTitle("Chat info").click();
    await page
      .getByRole("combobox", { name: "Disappearing messages" })
      .selectOption("30");
    await expect(
      row(bob, "Alice Chen set disappearing messages to 30 seconds"),
    ).toBeVisible();
    await expect(
      bob.locator("header").getByTitle("Disappearing messages"),
    ).toHaveText("30s");

    await page.keyboard.press("Escape");
    await expect(
      page.getByRole("complementary", { name: "Chat info" }),
    ).toHaveCount(0);
    await composer(bob).fill("This message has a deadline");
    await composer(bob).press("Enter");
    const expiring = row(page, "This message has a deadline");
    await expect(expiring.getByLabel("Disappearing message")).toBeVisible();
    await bob.getByTitle("Chat info").click();
    await bob
      .getByRole("combobox", { name: "Disappearing messages" })
      .selectOption("0");
    await expect(
      row(page, "Bob Rivera turned off disappearing messages"),
    ).toBeVisible();
    await page.clock.fastForward(32_000);
    await expect(expiring).toHaveCount(0);
    await expect(reply).toHaveCount(1);
  } finally {
    await bob.close();
  }
});

test("two users exchange plaintext messages and see live presence", async ({
  page,
  browser,
}) => {
  const other = await browser.newPage();
  page.setDefaultTimeout(20000);
  other.setDefaultTimeout(20000);
  const sent: string[] = [];
  page.on("websocket", (socket) =>
    socket.on("framesent", ({ payload }) => {
      const value = payload.toString();
      if (value.includes('"type":"message:send"')) sent.push(value);
    }),
  );
  await demoLogin(page, "alice");
  await page.getByRole("button", { name: /Bob Rivera/ }).click();
  await demoLogin(other, "bob");
  const header = page.locator("header").filter({ hasText: "Bob Rivera" });
  await expect(header.getByText("Online", { exact: true })).toBeVisible();
  await page.getByLabel("Message", { exact: true }).fill("hello bob");
  await page.getByTitle("Send message").click();
  await other.getByRole("button", { name: /Alice Chen/ }).click();
  await expect(other.locator("section").getByText("hello bob")).toBeVisible();
  expect(sent).toHaveLength(1);
  const sentMessage = JSON.parse(sent[0]);
  expect(sentMessage).toMatchObject({
    content: "hello bob",
  });
  expect(sentMessage).not.toHaveProperty("is_encrypted");
  expect(sentMessage).not.toHaveProperty("encryption_metadata");
  expect(sentMessage).not.toHaveProperty("attachments");
  await other.getByLabel("Message", { exact: true }).fill("hello alice");
  await other.getByTitle("Send message").click();
  await expect(page.getByText("hello alice").first()).toBeVisible();
  await other.close();
  const lastSeen = header.locator("time");
  await expect(header.getByText(/^Last seen /)).toBeVisible();
  await expect(lastSeen).toHaveAttribute("datetime", /^\d{4}-\d{2}-\d{2}T/);
  const disconnectedAt = Date.parse((await lastSeen.getAttribute("datetime")) ?? "");
  expect(disconnectedAt).toBeGreaterThan(0);
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: /Bob Rivera/ }).click();
  await expect(lastSeen).toBeVisible();
  expect(Date.parse((await lastSeen.getAttribute("datetime")) ?? "")).toBe(disconnectedAt);
  await expect(page.locator("section").getByText("hello alice")).toBeVisible();
  await page.getByTitle("Settings").click();
  await page.getByText("Log out", { exact: true }).click();
  await expect(page.getByRole("heading", { name: phoneHeading })).toBeVisible();
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: phoneHeading })).toBeVisible();
});

test("new user sets up a PIN and persists an initials avatar color", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText(/password|email/i)).toHaveCount(0);
  await enterDemoCode(page, "+12025550106");
  await page.getByLabel("Display name").fill("Test Person");
  await expect(page.getByLabel("Username")).toHaveCount(0);
  await page.getByRole("button", { name: "Choose #7851B9" }).click();
  await page.getByText("Finish setup").click();
  await expect(
    page.getByRole("heading", { name: "Create your Signal PIN" }),
  ).toBeVisible();
  await page.reload();
  await createPin(page);
  await page.getByTitle("Settings").click();
  await expect(page.getByLabel("Avatar color")).toHaveValue("#7851b9");
  await expect(page.getByLabel("Bio")).toHaveCount(0);
  await page.getByLabel("Avatar color").fill("#245786");
  await page.getByText("Save profile", { exact: true }).click();
  await expect(page.getByRole("dialog", { name: "Settings" })).toHaveCount(0);
  await expect(page.getByTitle("Profile").getByText("TP")).toHaveCSS(
    "background-color",
    "rgb(36, 87, 134)",
  );
  await page.getByTitle("Settings").click();
  await page
    .getByRole("button", { name: "Notifications", exact: true })
    .click();
  await expect(page.getByText("Coming Soon", { exact: true })).toBeVisible();
  await page.getByText("Log out", { exact: true }).click();
  await enterDemoCode(page, "+12025550106");
  await verifyPin(page);
  await page.getByTitle("Settings").click();
  await expect(page.getByLabel("Avatar color")).toHaveValue("#245786");
  await page.getByText("Privacy").click();
  await expect(page.getByText("Remove PIN")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Change PIN" })).toBeVisible();
});

test("mobile can open a chat and return to the conversation filter", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 780 });
  await demoLogin(page, "alice");
  await expect(
    page.getByRole("textbox", { name: "Message", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: /Bob Rivera/ }).click();
  await expect(
    page.getByRole("textbox", { name: "Message", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Search conversations" }),
  ).toBeHidden();
  await page.getByTitle("Back to chats").click();
  await page
    .getByRole("textbox", { name: "Search conversations" })
    .fill("No such conversation");
  await expect(page.getByText("No conversations found")).toBeVisible();
});

test("simultaneous unauthorized requests share a refresh and retry", async ({
  page,
}) => {
  await demoLogin(page, "maya");
  await expect(
    page.getByRole("button", { name: /Engineering Team/ }),
  ).toBeVisible();
  await expect(page.locator("section time").first()).toBeVisible();
  let count = 0;
  let firstToken = "";
  const blocked = new Set<string>();
  let release!: () => void;
  const both = new Promise<void>((resolve) => {
    release = resolve;
  });
  page.on("request", (r) => {
    if (r.url().endsWith("/api/auth/refresh") && r.method() === "POST") count++;
  });
  await page.route(
    /\/api\/(auth\/me|conversations\/[^/]+\/messages)$/,
    async (route) => {
      const r = route.request();
      if (!["GET", "PATCH"].includes(r.method())) return route.continue();
      firstToken ||= r.headers().authorization;
      if (r.headers().authorization !== firstToken) return route.continue();
      blocked.add(r.url());
      if (blocked.size === 2) release();
      await both;
      await route.fulfill({
        status: 401,
        json: { detail: "expired" },
        headers: { "Access-Control-Allow-Origin": "http://127.0.0.1:3137" },
      });
    },
  );
  const name = await page.locator("section h2").first().innerText();
  const nextChat =
    name === "Engineering Team" ? "Alice Chen" : "Engineering Team";
  await page.getByRole("button", { name: nextChat, exact: true }).click();
  await page.getByTitle("Settings").click();
  await page.getByText("Save profile", { exact: true }).click();
  await expect(page.getByRole("dialog", { name: "Settings" })).toHaveCount(0);
  await expect(page.locator("section time").first()).toBeVisible();
  expect(blocked.size).toBe(2);
  expect(count).toBe(1);
});

test("failed refresh clears protected UI and redirects once", async ({
  page,
}) => {
  await demoLogin(page, "david");
  await expect(page.locator("section time").first()).toBeVisible();
  let refreshes = 0;
  await page.route(/\/api\/auth\/(me|refresh)$/, (route) => {
    if (route.request().method() === "OPTIONS") return route.continue();
    if (route.request().url().endsWith("/refresh")) refreshes++;
    return route.fulfill({
      status: 401,
      json: { detail: "expired" },
      headers: { "Access-Control-Allow-Origin": "http://127.0.0.1:3137" },
    });
  });
  await page.getByTitle("Settings").click();
  await page.getByText("Save profile", { exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(
    page.getByText("Session expired. Please sign in again."),
  ).toBeVisible();
  await expect(page.getByLabel("Phone number", { exact: true })).toBeVisible();
  expect(refreshes).toBe(1);
});

test("image and document uploads appear once and download privately", async ({
  page,
  browser,
}) => {
  const other = await browser.newPage();
  await demoLogin(page, "alice");
  await demoLogin(other, "bob");
  await page.getByRole("button", { name: /Bob Rivera/ }).click();
  await other.getByRole("button", { name: /Alice Chen/ }).click();
  const image = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7ZkXcAAAAASUVORK5CYII=",
    "base64",
  );
  await page.locator("#chat-drop-input").setInputFiles({
    name: "sample.png",
    mimeType: "image/png",
    buffer: image,
  });
  await page.getByLabel("Message", { exact: true }).fill("Photo caption");
  const uploaded = page.waitForResponse(
    (response) =>
      response.url().endsWith("/messages/media") &&
      response.request().method() === "POST",
  );
  await page.getByTitle("Send message").click();
  const response = await uploaded;
  expect(response.status()).toBe(201);
  const message = await response.json();
  expect(message).toMatchObject({
    content: "Photo caption",
    attachments: [{ original_filename: "sample.png", mime_type: "image/png" }],
  });
  expect(message).not.toHaveProperty("is_encrypted");
  expect(message).not.toHaveProperty("encryption_metadata");
  expect(message).not.toHaveProperty("story_reply_preview");
  expect(message.attachments[0]).not.toHaveProperty("duration_ms");
  expect(message.attachments[0]).not.toHaveProperty("waveform");
  const stored = await page.request.get(
    new URL(message.attachments[0].url, response.url()).href,
    {
      headers: {
        Authorization: response.request().headers().authorization,
      },
    },
  );
  expect(stored.ok()).toBe(true);
  expect(await stored.body()).toEqual(image);
  await expect(
    page.getByRole("button", { name: "Open sample.png" }),
  ).toHaveCount(1);
  await expect(
    other.getByRole("button", { name: "Open sample.png" }),
  ).toHaveCount(1);
  await page.getByRole("button", { name: "Open sample.png" }).click();
  await expect(
    page.getByRole("dialog", { name: "Image viewer" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page.locator("#chat-drop-input").setInputFiles({
    name: "readme.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7\n%%EOF"),
  });
  await page.getByTitle("Send message").click();
  await expect(other.getByTitle("Download readme.pdf")).toBeVisible();
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: /Bob Rivera/ }).click();
  await expect(
    page.getByRole("button", { name: "Open sample.png" }),
  ).toHaveCount(1);
  await other.close();
});

test("add a contact by formatted phone immediately and show it as saved", async ({
  page,
}) => {
  await page.goto("/");
  await enterDemoCode(page, "+12025550107");
  await page.getByLabel("Display name").fill("Lookup Tester");
  await page.getByText("Finish setup").click();
  await createPin(page);
  await expect(page.getByRole("heading", { name: "Chats" })).toBeVisible();

  await page.getByTitle("Add contact").click();
  const dialog = page.getByRole("dialog", { name: "Add contact" });
  await dialog.getByLabel("Nickname").fill("Bobby");
  const lookup = dialog.getByLabel("Phone or username");
  await lookup.fill("+1 (202) 555-0102");
  await lookup.press("Enter");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Bob Rivera" })).toBeVisible();

  await page.getByTitle("Add contact").click();
  await lookup.fill("@BOB");
  await expect(dialog.getByText("Saved", { exact: true })).toBeVisible();
  await expect(dialog.getByText("+1 (202) 555-0102", { exact: true })).toBeVisible();
  await lookup.press("Enter");
  await expect(dialog.getByRole("alert")).toHaveText(
    "This user is already in your contacts.",
  );
});

test("group membership and admin controls update live across sessions", async ({
  page,
  browser,
}) => {
  const bob = await browser.newPage();
  const elena = await browser.newPage();
  try {
    await demoLogin(page, "alice");
    await demoLogin(bob, "bob");
    await demoLogin(elena, "elena");
    const group = (tab: Page) =>
      tab.getByRole("button", { name: /Engineering Team/ });
    for (const tab of [page, bob]) {
      await group(tab).click();
      await tab.getByTitle("Chat info").click();
    }
    const aliceInfo = page.getByRole("complementary", { name: "Chat info" });
    const bobInfo = bob.getByRole("complementary", { name: "Chat info" });
    const bobActions = aliceInfo.getByRole("button", {
      name: "Actions for Bob Rivera",
    });
    await expect(
      bobInfo.getByRole("button", { name: "Add Members" }),
    ).toHaveCount(0);
    await bobActions.click();
    await expect(aliceInfo.getByText("Make Group Admin")).toBeVisible();
    await aliceInfo.getByRole("heading", { name: "Members" }).click();
    await expect(aliceInfo.getByText("Make Group Admin")).toHaveCount(0);
    await bobActions.click();
    await aliceInfo.getByRole("button", { name: "Make Group Admin" }).click();
    await expect(
      bobInfo.getByRole("button", { name: "Add Members" }),
    ).toBeVisible();
    await expect(
      bob
        .locator("section")
        .getByText("Alice Chen made Bob Rivera an admin", { exact: true }),
    ).toBeVisible();

    await bobInfo.getByRole("button", { name: "Add Members" }).click();
    const add = bob.getByRole("dialog", { name: "Add members" });
    await add.getByRole("button", { name: "Phone or username" }).click();
    await add
      .getByRole("textbox", { name: "Phone number or username" })
      .fill("+1 (202) 555-0105");
    await add.getByRole("button", { name: "Add member", exact: true }).click();
    await expect(group(elena)).toBeVisible();
    await expect(elena.getByRole("status")).toHaveText(
      "You were added to Engineering Team",
    );
    await group(elena).click();
    await expect(
      elena
        .locator("section")
        .getByText("Bob Rivera added Elena Brooks", { exact: true }),
    ).toBeVisible();

    await bobActions.click();
    await aliceInfo.getByRole("button", { name: "Dismiss as Admin" }).click();
    await expect(
      bobInfo.getByRole("button", { name: "Add Members" }),
    ).toHaveCount(0);
    await expect(
      bob
        .locator("section")
        .getByText("Alice Chen dismissed Bob Rivera as admin", {
          exact: true,
        }),
    ).toBeVisible();

    await aliceInfo
      .getByRole("button", { name: "Actions for Elena Brooks" })
      .click();
    await aliceInfo.getByRole("button", { name: "Remove from Group" }).click();
    await aliceInfo
      .getByRole("button", { name: "Remove", exact: true })
      .click();
    await expect(group(elena)).toHaveCount(0);
    await expect(
      elena.getByRole("heading", { name: "Select a conversation" }),
    ).toBeVisible();
    await expect(elena.getByRole("status")).toHaveText(
      "You were removed from Engineering Team",
    );
  } finally {
    await bob.close();
    await elena.close();
  }
});
