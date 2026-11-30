# Kiroween 2026 submission draft

## Project name
PromptLens

## Elevator pitch (under 200 characters)
Upload any image and get ready-to-use prompts for AI art tools. Chinese, English, Midjourney and negative prompts, plus paid image generation with credits.

## Inspiration
People see a picture they love but cannot describe it in words an AI art tool understands. We wanted one upload to give a prompt they can paste straight into their tool.

## What it does
- Upload an image. A vision model reads it and breaks it into 8 parts (subject, style, light, color, and more).
- Returns four prompts: Chinese, English, Midjourney, and a negative prompt.
- Email sign-up with a verification code, 5 free tries, and a credit system with refunds on failures and abuse limits.
- Paid image generation: redeem codes add credits, 3 credits per image.

## How we built it
Python backend with a small web front end. Vision model: Qwen3-VL (Alibaba Bailian). Image model: Qwen-Image. Email via SMTP. SQLite for accounts and credits. 50 automated self-tests.

## How Kiro was used (required)
FILL IN before submitting: which Kiro features you used (vibe coding, specs, steering docs, agent hooks, MCP) and one real example of each.

## Category
Pick after reading the rules page: Resurrection / Frankenstein / Skeleton Crew (2025 names; check 2026 names).

## Links to add
- Public demo URL (needs the server)
- Code repository URL (public GitHub)
- Demo video (about 3 minutes)
