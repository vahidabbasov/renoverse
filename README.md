<p align="center">
  <img src="brand/logo/renoverse-signage.svg" alt="Renoverse — whole-home renovation" width="440">
</p>

# Renoverse

Internal portal for **Renoverse**, a whole-home renovation company — kitchens, baths,
basements, additions and whole homes.

The portal will be built in **Python**. The app stack and first features are the next step.

## What's here

- [`brand/`](brand/) — logo files and the [brand guide](brand/BRAND.md)

## Working on another computer

This repo is the single source of truth, so you can work from your MacBook or your home PC.

First time on a new machine:

```bash
git clone https://github.com/vahidabbasov/renoverse.git
cd renoverse
```

Every time you sit down to work:

```bash
git pull
```

When you're done:

```bash
git add -A
git commit -m "Describe what you changed"
git push
```

Never commit passwords or API keys. They will go in a `.env` file, which git ignores.
