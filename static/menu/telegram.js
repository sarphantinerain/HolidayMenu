const app = window.Telegram?.WebApp;
if (app) {
    app.ready();
    app.expand();
}
