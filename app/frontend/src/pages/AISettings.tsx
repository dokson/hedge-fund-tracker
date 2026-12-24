import { useState, useEffect, useMemo } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AI_PROVIDERS, getConfiguredProviders, type ProviderAccess } from "@/lib/aiClient";
import { IDENTIFIER_INPUT } from "@/lib/forms";
import {
  getModels,
  generateModelsCSV,
  saveFileToDisk,
  clearCache,
  isModelProvider,
  MODEL_PROVIDERS,
  PROVIDER_DISPLAY_NAMES,
  type AIModel,
  type ModelProvider,
} from "@/lib/dataService";
import { Cpu, Eye, EyeOff, Trash2, Save, Plus } from "lucide-react";
import { EmptyState } from "@/components/ui/EmptyState";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SearchInput } from "@/components/ui/SearchInput";
import { Field } from "@/components/ui/Field";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { StatusChip } from "@/components/ui/StatusChip";
import { TextLink } from "@/components/ui/TextLink";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { usePageMeta, pageTitle } from "@/hooks/usePageMeta";
import { ROUTES } from "@/lib/routes";
import { matchesQuery } from "@/lib/utils";
import { canonicalUrl } from "@/lib/seo";
import { LoadingState } from "@/components/ui/LoadingState";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ConfirmDialog, DetailList } from "@/components/ui/ConfirmDialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { toast } from "@/components/ui/toast";
import { IS_GH_PAGES_MODE } from "@/lib/config";
import { DIALOG_AUTOFOCUS } from "@/lib/dialog";

export default function AISettingsPage() {
  usePageMeta({
    title: pageTitle("AI Settings"),
    description: "Provider API keys and the model catalogue used by ranking and due diligence.",
    canonical: canonicalUrl(ROUTES.aiSettings),
  });

  return (
    <div className="min-w-0 space-y-6 max-w-screen-2xl [&_button]:min-h-10 md:[&_button]:min-h-0 [&_input]:min-h-10 md:[&_input]:min-h-0">
      <PageHeader
        title="AI Settings"
        icon={Cpu}
        description="Configure provider access and the models available for ranking and due diligence."
      />

      <Tabs defaultValue="keys">
        <TabsList aria-label="AI settings">
          <TabsTrigger value="keys">API Keys</TabsTrigger>
          <TabsTrigger value="models">AI Models</TabsTrigger>
        </TabsList>
        <TabsContent value="keys" className="mt-6" findable>
          <APIKeysTab />
        </TabsContent>
        <TabsContent value="models" className="mt-6" findable>
          <ModelsTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}

/* ═══════════════════════════════════════════
   API Keys Tab
   ═══════════════════════════════════════════ */
const API_BASE = window.location.origin;

const CLIENT_TO_PROVIDER_ID: Record<string, string> = {
  Google: "google",
  Groq: "groq",
  NVIDIA: "nvidia",
  OpenRouter: "openrouter",
  ZAI: "zai",
};

function APIKeysTab() {
  const [access, setAccess] = useState<ProviderAccess | null>(null);
  const [loadError, setLoadError] = useState("");
  const [saving, setSaving] = useState(false);
  const [envKeys, setEnvKeys] = useState<Record<string, string>>({});
  const [visible, setVisible] = useState<Record<string, boolean>>({});
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [providerToDelete, setProviderToDelete] = useState<(typeof AI_PROVIDERS)[number] | null>(
    null,
  );
  const { data: allModels = [] } = useQuery({
    queryKey: ["models"],
    queryFn: getModels,
  });

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void getConfiguredProviders(signal)
      .then(async (providers) => {
        if (providers.local) {
          const res = await fetch(`${API_BASE}/api/settings/env`, { signal, cache: "no-store" });
          if (!res.ok) throw new Error("Failed to load local API keys");
          setEnvKeys(await res.json());
        }
        setAccess(providers);
      })
      .catch((error: unknown) => {
        if (!signal.aborted) {
          setLoadError(error instanceof Error ? error.message : "Failed to load provider access");
        }
      });
    return () => controller.abort();
  }, []);

  if (loadError) return <p className="text-sm text-negative">{loadError}</p>;
  if (!access) return <LoadingState message="Loading provider access…" size="sm" />;

  const configuredProviders = AI_PROVIDERS.map((provider) => {
    const stored = access.keys.find((key) => key.provider === provider.id);
    return { provider, stored, hasKey: Boolean(stored || envKeys[provider.envKey]) };
  });

  const toggleVisibility = (id: string) => setVisible((prev) => ({ ...prev, [id]: !prev[id] }));

  const saveKey = async (provider: (typeof AI_PROVIDERS)[number], value: string) => {
    setSaving(true);
    try {
      const stored = access.keys.find((key) => key.provider === provider.id);
      if (stored) {
        const res = await fetch(`${API_BASE}/api/me/api-keys/${stored.id}`, { method: "DELETE" });
        if (!res.ok) throw new Error();
        setAccess({ ...access, keys: access.keys.filter((key) => key.id !== stored.id) });
      } else if (access.local) {
        const res = await fetch(`${API_BASE}/api/settings/env`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ [provider.envKey]: value }),
        });
        if (!res.ok) throw new Error();
        setEnvKeys((prev) => ({ ...prev, [provider.envKey]: value }));
      } else {
        const res = await fetch(`${API_BASE}/api/me/api-keys`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: provider.id, plaintext: value }),
        });
        if (!res.ok) throw new Error();
        const key: ProviderAccess["keys"][number] = await res.json();
        setAccess({ ...access, keys: [key, ...access.keys] });
      }
      setDrafts((prev) => ({ ...prev, [provider.id]: "" }));
      setVisible((prev) => ({ ...prev, [provider.id]: false }));
      toast.success(value ? `API key saved for ${provider.name}` : "API key removed");
    } catch {
      toast.error(value ? "Failed to save key" : "Failed to remove key");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteRequest = (provider: (typeof AI_PROVIDERS)[number]) => {
    setProviderToDelete(provider);
    setDeleteDialogOpen(true);
  };

  const handleConfirmDelete = async () => {
    if (!providerToDelete) return;
    await saveKey(providerToDelete, "");
    setDeleteDialogOpen(false);
    setProviderToDelete(null);
  };

  const configuredCount = configuredProviders.filter(({ hasKey }) => hasKey).length;

  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground">
        {access.local
          ? "New keys are saved to your local .env file, which is not tracked by Git."
          : "Keys are encrypted for your account and cannot be viewed after saving."}
      </p>

      {IS_GH_PAGES_MODE && (
        <Panel title="Read-only mode" className="text-sm">
          <p className="p-3 text-muted-foreground" role="note">
            Configuration is disabled in this web demo. To manage API keys and models, run the
            application in your local environment.
          </p>
        </Panel>
      )}

      {/* Provider status overview */}
      <Panel title="Provider access">
        <div className="p-3 space-y-4">
          <p className="text-sm tabular-nums">
            <span className="metric-label mr-2">Configured</span>
            {configuredCount} / {AI_PROVIDERS.length}
          </p>
          <div className="divide-y divide-border">
            {configuredProviders.map(({ provider, hasKey }) => {
              const models = allModels.filter(
                (m) => CLIENT_TO_PROVIDER_ID[m.client] === provider.id,
              );
              return (
                <div key={provider.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                  <span className="min-w-0 flex-1">{provider.name}</span>
                  {hasKey && models.length > 0 && (
                    <span className="text-xs text-muted-foreground tabular-nums">
                      {models.length} model{models.length > 1 ? "s" : ""}
                    </span>
                  )}
                  <StatusChip tone={hasKey ? "positive" : "warning"}>
                    {hasKey ? "Configured" : "Missing key"}
                  </StatusChip>
                </div>
              );
            })}
          </div>

          {configuredCount === 0 && (
            <p className="text-xs text-negative">
              No API key configured. Add at least one key below to enable AI features.
            </p>
          )}

          <p className="text-xs text-muted-foreground">
            Each AI page lets you select which model to use from the available providers.
          </p>
        </div>
      </Panel>

      <ConfirmDialog
        open={deleteDialogOpen}
        onOpenChange={setDeleteDialogOpen}
        icon={Trash2}
        title="Remove API Key"
        description={
          <>
            You are about to remove the API key for <strong>{providerToDelete?.name}</strong>.
          </>
        }
        confirmLabel="Remove Key"
        onConfirm={handleConfirmDelete}
        destructive
      >
        <div className="space-y-2 text-sm text-muted-foreground">
          <p>
            {access.keys.some((key) => key.provider === providerToDelete?.id)
              ? "This revokes the active key for your account."
              : "This permanently removes the key from your local .env file."}
          </p>
          <p>Make sure you have a copy of the key before proceeding.</p>
        </div>
      </ConfirmDialog>

      {/* API Keys management */}
      <div className="space-y-3">
        <h2 className="section-title">API Keys</h2>

        {configuredProviders.map(({ provider, hasKey, stored }) => {
          const isVisible = visible[provider.id] || false;
          const draft = drafts[provider.id] || "";

          return (
            <Panel
              key={provider.id}
              title={provider.name}
              level={3}
              headerClassName="h-auto min-h-11 flex-wrap py-2"
              aside={
                <>
                  <StatusChip tone={hasKey ? "positive" : "warning"}>
                    {hasKey ? "Configured" : "Missing key"}
                  </StatusChip>
                  <TextLink
                    href={provider.link}
                    arrow
                    className="min-h-10 text-xs font-normal md:min-h-0"
                  >
                    Get key
                  </TextLink>
                </>
              }
            >
              <div className="p-3 space-y-3">
                <Field label={`${provider.name} API key`} htmlFor={`api-key-${provider.id}`}>
                  {access.local && !stored && (
                    <code className="break-all text-xs font-mono text-muted-foreground">
                      {provider.envKey}
                    </code>
                  )}
                  <div className="flex gap-2">
                    <div className="relative min-w-0 flex-1">
                      <Input
                        id={`api-key-${provider.id}`}
                        {...IDENTIFIER_INPUT}
                        type={isVisible ? "text" : "password"}
                        value={
                          hasKey
                            ? isVisible && !stored
                              ? envKeys[provider.envKey] || ""
                              : "••••••••••••"
                            : draft
                        }
                        onChange={
                          hasKey
                            ? undefined
                            : (e) =>
                                setDrafts((prev) => ({
                                  ...prev,
                                  [provider.id]: e.target.value,
                                }))
                        }
                        placeholder={hasKey ? "" : provider.hint}
                        aria-label={`${provider.name} API key`}
                        className="h-10 pr-11 font-mono text-xs"
                        autoComplete="off"
                        spellCheck={false}
                        readOnly={hasKey || saving}
                      />
                      {!stored && (
                        <button
                          type="button"
                          onClick={() => toggleVisibility(provider.id)}
                          aria-label={isVisible ? "Hide API key" : "Show API key"}
                          className="absolute right-0 top-0 h-10 w-10 inline-flex items-center justify-center rounded-md text-muted-foreground hover:text-foreground focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          {isVisible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </button>
                      )}
                    </div>

                    {hasKey ? (
                      <Button
                        variant="outline"
                        size="icon"
                        onClick={() => handleDeleteRequest(provider)}
                        disabled={saving}
                        title="Remove key"
                        aria-label={`Remove ${provider.name} key`}
                        className="h-10 w-10 shrink-0 text-negative hover:text-negative"
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    ) : (
                      <Button
                        variant={draft.trim() ? "default" : "outline"}
                        size="icon"
                        onClick={() => saveKey(provider, draft.trim())}
                        title="Save key"
                        aria-label={`Save ${provider.name} key`}
                        className="h-10 w-10 shrink-0"
                        disabled={saving || !draft.trim() || IS_GH_PAGES_MODE}
                      >
                        <Save className="h-4 w-4" />
                      </Button>
                    )}
                  </div>
                </Field>

                {hasKey && (
                  <div className="space-y-1 pt-1">
                    <p className="metric-label">Available models</p>
                    {allModels
                      .filter((m) => CLIENT_TO_PROVIDER_ID[m.client] === provider.id)
                      .map((m) => (
                        <p key={m.id} className="break-words text-xs text-muted-foreground">
                          {m.description}
                        </p>
                      ))}
                  </div>
                )}
              </div>
            </Panel>
          );
        })}
      </div>
    </div>
  );
}

/* ═══════════════════════════════════════════
   Models Tab
   ═══════════════════════════════════════════ */
function ModelsTab() {
  const [modelSearch, setModelSearch] = useState("");
  const [addDialogOpen, setAddDialogOpen] = useState(false);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [modelToDelete, setModelToDelete] = useState<AIModel | null>(null);

  const [newModelId, setNewModelId] = useState("");
  const [newModelDesc, setNewModelDesc] = useState("");
  const [newModelProvider, setNewModelProvider] = useState<ModelProvider>("Google");

  const queryClient = useQueryClient();

  const { data: models = [], isLoading: modelsLoading } = useQuery({
    queryKey: ["aiModels"],
    queryFn: getModels,
  });

  const filteredModels = useMemo(() => {
    return models.filter((m) => matchesQuery(modelSearch, m.id, m.description, m.client));
  }, [models, modelSearch]);

  const modelsByClient = useMemo(() => {
    const groups = new Map<string, AIModel[]>();
    for (const m of filteredModels) {
      const arr = groups.get(m.client) || [];
      arr.push(m);
      groups.set(m.client, arr);
    }
    return groups;
  }, [filteredModels]);

  const invalidateModels = () => {
    clearCache("models");
    void queryClient.invalidateQueries({ queryKey: ["aiModels"] });
  };

  const handleAddModel = async () => {
    if (!newModelId.trim() || !newModelDesc.trim()) return;
    const updatedModels: AIModel[] = [
      ...models,
      {
        id: newModelId.trim(),
        description: newModelDesc.trim(),
        client: newModelProvider,
      },
    ];
    const csv = generateModelsCSV(updatedModels);
    try {
      await saveFileToDisk(csv, "models.csv");
      toast.success(`Model "${newModelDesc.trim()}" added`);
      invalidateModels();
    } catch (e: unknown) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
    setAddDialogOpen(false);
    resetAddForm();
  };

  const handleConfirmDelete = async () => {
    if (!modelToDelete) return;
    const updatedModels = models.filter((m) => m.id !== modelToDelete.id);
    const csv = generateModelsCSV(updatedModels);
    try {
      await saveFileToDisk(csv, "models.csv");
      toast.success(`Model "${modelToDelete.description}" removed`);
      invalidateModels();
    } catch (e: unknown) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
    setDeleteDialogOpen(false);
    setModelToDelete(null);
  };

  const resetAddForm = () => {
    setNewModelId("");
    setNewModelDesc("");
    setNewModelProvider("Google");
  };

  const displayName = (client: string) => PROVIDER_DISPLAY_NAMES[client] || client;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <SearchInput
          label="Search model, provider"
          size="sm"
          value={modelSearch}
          onChange={(e) => setModelSearch(e.target.value)}
          wrapperClassName="min-w-0 flex-1 basis-full sm:basis-auto sm:max-w-sm"
        />
        <span className="text-xs text-muted-foreground tabular-nums">
          {filteredModels.length} / {models.length} models
        </span>
        <Button
          size="sm"
          className="gap-1.5 ml-auto"
          onClick={() => {
            resetAddForm();
            setAddDialogOpen(true);
          }}
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" /> Add Model
        </Button>
      </div>

      <p className="text-xs text-muted-foreground">
        Source: <code className="font-mono bg-muted px-1 py-0.5">database/models.csv</code>.
        Providers: {MODEL_PROVIDERS.map((p) => PROVIDER_DISPLAY_NAMES[p] || p).join(", ")}
      </p>

      {modelsLoading ? (
        <LoadingState message="Loading models…" size="sm" />
      ) : models.length === 0 ? (
        <EmptyState padding="sm" title="No models configured. Add one to get started." />
      ) : filteredModels.length === 0 ? (
        <EmptyState padding="sm" title="No models match your search." />
      ) : (
        <div className="space-y-4">
          {[...modelsByClient.entries()].map(([client, clientModels]) => (
            <Panel
              key={client}
              title={displayName(client)}
              aside={
                <span className="tabular-nums">
                  {clientModels.length} model
                  {clientModels.length !== 1 ? "s" : ""}
                </span>
              }
            >
              <div className="divide-y divide-border">
                {clientModels.map((m) => (
                  <div key={m.id} className="flex items-start justify-between gap-3 px-3 py-3">
                    <div className="min-w-0 space-y-1">
                      <p className="break-words text-sm font-medium">{m.description}</p>
                      <p className="break-all text-xs text-muted-foreground font-mono">{m.id}</p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-10 w-10 shrink-0 text-negative hover:text-negative md:h-8 md:w-8"
                      onClick={() => {
                        setModelToDelete(m);
                        setDeleteDialogOpen(true);
                      }}
                      title="Remove model"
                      aria-label={`Remove model ${m.description}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                ))}
              </div>
            </Panel>
          ))}
        </div>
      )}

      {/* Add Model Dialog */}
      <Dialog open={addDialogOpen} onOpenChange={setAddDialogOpen}>
        <DialogContent className="max-h-[90dvh] w-[calc(100%_-_2rem)] overflow-y-auto sm:max-w-md [&_button]:min-h-10 [&_input]:min-h-10">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Plus className="h-5 w-5" aria-hidden="true" /> Add AI Model
            </DialogTitle>
            <DialogDescription>Add a new model to the configuration.</DialogDescription>
          </DialogHeader>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleAddModel();
            }}
          >
            <div className="space-y-4 py-2">
              <Field label="Provider" htmlFor="model-provider">
                <Select
                  value={newModelProvider}
                  onValueChange={(v) => {
                    if (isModelProvider(v)) setNewModelProvider(v);
                  }}
                >
                  <SelectTrigger id="model-provider" className="min-h-10 bg-card">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {MODEL_PROVIDERS.map((p) => (
                      <SelectItem key={p} value={p}>
                        {PROVIDER_DISPLAY_NAMES[p] || p}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
              <Field label="Model ID" htmlFor="model-id">
                <Input
                  {...DIALOG_AUTOFOCUS}
                  id="model-id"
                  name="model_id"
                  required
                  pattern=".*\S.*"
                  autoComplete="off"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  placeholder="e.g. xai/grok-3-mini"
                  value={newModelId}
                  onChange={(e) => setNewModelId(e.target.value)}
                  className="font-mono text-sm"
                />
              </Field>
              <Field label="Description" htmlFor="model-desc">
                <Input
                  id="model-desc"
                  name="description"
                  required
                  pattern=".*\S.*"
                  autoComplete="off"
                  placeholder="e.g. Grok-3 Mini (best)"
                  value={newModelDesc}
                  onChange={(e) => setNewModelDesc(e.target.value)}
                />
              </Field>
            </div>
            <DialogFooter className="gap-2 sm:gap-0">
              <Button type="button" variant="outline" onClick={() => setAddDialogOpen(false)}>
                Cancel
              </Button>
              <Button type="submit">Add Model</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={deleteDialogOpen}
        onOpenChange={setDeleteDialogOpen}
        icon={Trash2}
        title="Remove AI Model"
        description={
          <>
            Remove <strong>{modelToDelete?.description}</strong> (
            {modelToDelete ? displayName(modelToDelete.client) : ""}) from the configuration.
          </>
        }
        confirmLabel="Confirm Remove"
        onConfirm={handleConfirmDelete}
        destructive
      >
        {modelToDelete && (
          <DetailList
            items={[
              { label: "Model", value: modelToDelete.description },
              {
                label: "ID",
                value: <span className="break-all font-mono text-xs">{modelToDelete.id}</span>,
              },
              { label: "Provider", value: displayName(modelToDelete.client) },
            ]}
          />
        )}
      </ConfirmDialog>
    </div>
  );
}
