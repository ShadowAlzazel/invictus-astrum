<script>
  // Signing in (astrum/accounts.py).
  import { api } from './api.js';

  export let onsigned = () => {};      // (user)
  export let preview = null;           // the server's preview level ({level, name, notes}), if it shows one to guests
  export let onguest = () => {};

  let name = '', password = '', problem = '', busy = false;
  async function submit() {
    busy = true; problem = '';
    try { onsigned((await api.signIn(name, password)).user); }
    catch (err) { problem = String(err.message ?? err); }
    finally { busy = false; }
  }
</script>

<aside class="glass framed rise" data-ui>
  <p class="strip"><b>//</b>Invictus Astrum<span>sign in</span></p>
  <form on:submit|preventDefault={submit} title="The users are data/users.toml on the server; add one with python -m astrum.accounts NAME PASSWORD">
    <label for="signin-name">Name</label>
    <input id="signin-name" bind:value={name} autocomplete="username" autofocus />
    <label for="signin-password">Password</label>
    <input id="signin-password" type="password" bind:value={password} autocomplete="current-password" />
    {#if problem}<p class="problem">{problem}</p>{/if}
    <button class="enter" type="submit" disabled={busy || !name}>Sign in ▸</button>
  </form>
  {#if preview}
    <button class="guest" on:click={onguest} title={preview.notes}>or look around as a guest: <b>{preview.name}</b> ▸</button>
  {/if}
</aside>

<style>
  aside {
    position: fixed; top: 20px; left: 20px; width: 340px; z-index: 25;
    padding: 16px 20px 18px; }
  form { display: grid; grid-template-columns: auto 1fr; align-items: center; gap: 8px 12px; }
  label { color: var(--dim); font-size: 10px; letter-spacing: 0.14em; text-transform: uppercase; }
  input { background: color-mix(in srgb, var(--void) 50%, transparent); border: 1px solid var(--line-strong); color: var(--ink); font: inherit; padding: 6px 8px; }
  input:focus { outline: none; border-color: var(--fuchsia); }
  .problem { grid-column: 1 / -1; color: var(--warn); font-size: 12px; margin: 0; }
  .enter { grid-column: 2; justify-self: start; margin-top: 4px; background: none; border: 0; padding: 0; color: var(--ink); font-family: var(--display); font-size: 15px; box-shadow: inset 0 -1px 0 var(--fuchsia); }
  .enter:disabled { color: var(--dim); box-shadow: none; }
  .guest { display: block; margin-top: 14px; padding: 10px 0 0; width: 100%; text-align: left; background: none; border: 0;
           border-top: 1px solid var(--line); color: var(--dim); font: inherit; font-size: 11px; }
  .guest b { color: var(--ink); font-family: var(--display); font-weight: 500; font-size: 14px; }
  .guest:hover b { box-shadow: inset 0 -1px 0 var(--fuchsia); }
</style>
