package org.oaap.loginguard;

import org.jboss.logging.Logger;
import org.keycloak.Config;
import org.keycloak.events.EventListenerProvider;
import org.keycloak.events.EventListenerProviderFactory;
import org.keycloak.events.Event;
import org.keycloak.events.admin.AdminEvent;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.KeycloakSessionFactory;
import org.keycloak.models.RealmModel;
import org.keycloak.models.utils.KeycloakModelUtils;
import org.keycloak.models.utils.PostMigrationEvent;

/**
 * Schaltet in jedem Realm Keycloaks Kontosperre nach Fehlversuchen ein
 * (Vorgabe von Keycloak: aus) -- beim Start in allen vorhandenen, auch in
 * master, und in jedem neuen, sobald er entsteht.
 *
 * Genau EINMAL je Realm: Das Attribut MARK merkt sich, dass die Vorgabe
 * gesetzt ist. Wer die Sperre danach in der Verwaltungsoberfläche ändert
 * oder abschaltet, behält seine Entscheidung. Ein Realm, der die Sperre
 * schon hat, bleibt wie er ist.
 *
 * Als Ereignis-Lauscher angemeldet, weil Keycloak dessen Fabrik immer lädt;
 * zu lauschen gibt es sonst nichts. Kein Realm muss ihn eintragen.
 */
public class LoginGuard implements EventListenerProviderFactory, EventListenerProvider {
    static final String MARK = "oaap.loginguard";
    private static final Logger LOG = Logger.getLogger(LoginGuard.class);

    static void guard(RealmModel realm) {
        if (realm == null || realm.getAttribute(MARK) != null) {
            return;
        }
        boolean had = realm.isBruteForceProtected();
        if (!had) {
            realm.setBruteForceProtected(true);
            realm.setPermanentLockout(false);          // nie für immer: sonst sperrt ein Fremder jeden aus
            realm.setFailureFactor(10);                // zehn Fehlversuche ...
            realm.setWaitIncrementSeconds(60);         // ... dann eine Minute, bei weiteren länger
            realm.setMaxFailureWaitSeconds(900);       // höchstens eine Viertelstunde
            realm.setMaxDeltaTimeSeconds(43200);       // nach zwölf Stunden zählt es von vorn
            realm.setQuickLoginCheckMilliSeconds(1000L);
            realm.setMinimumQuickLoginWaitSeconds(60); // Raten im Sekundentakt: sofort eine Minute
        }
        realm.setAttribute(MARK, "1");
        LOG.infof("oaap: Kontosperre nach Fehlversuchen im Realm '%s': %s", realm.getName(),
                  had ? "war schon an, unverändert" : "eingeschaltet");
    }

    @Override
    public void postInit(KeycloakSessionFactory factory) {
        factory.register(event -> {
            if (event instanceof PostMigrationEvent) {
                KeycloakModelUtils.runJobInTransaction(factory, session ->
                    session.realms().getRealmsStream().toList().forEach(realm -> {
                        session.getContext().setRealm(realm);
                        guard(realm);
                    }));
            } else if (event instanceof RealmModel.RealmPostCreateEvent created) {
                guard(created.getCreatedRealm());
            }
        });
    }

    @Override public EventListenerProvider create(KeycloakSession session) { return this; }
    @Override public void init(Config.Scope config) { }
    @Override public void onEvent(Event event) { }
    @Override public void onEvent(AdminEvent event, boolean includeRepresentation) { }
    @Override public void close() { }
    @Override public String getId() { return "oaap-loginguard"; }
}
