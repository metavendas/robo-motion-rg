-- Robo de motions diarios do YouTube (Rede Global). 21/12/2026.
-- So o service role (Edge robo-motion) le e grava: RLS ligado e sem politica.
create table if not exists public.robo_motion_tema (
  tema text primary key,
  nome text not null,
  ativo boolean not null default true,
  pausado boolean not null default false,
  motivo_pausa text,
  categorias text[] not null,
  tag_obrigatoria text,
  canal_handle text not null,
  voz text not null default 'pt-BR-Chirp3-HD-Charon',
  cor text not null default '#E3202B',
  ordem int not null default 0,
  atualizado_em timestamptz not null default now()
);
create table if not exists public.robo_motion_log (
  id bigserial primary key,
  dia date not null,
  tema text not null references public.robo_motion_tema(tema),
  artigo_id uuid not null,
  status text not null check (status in ('escolhido','publicado','falhou','pulado')),
  roteiro jsonb,
  videos jsonb,
  erro text,
  criado_em timestamptz not null default now(),
  atualizado_em timestamptz not null default now()
);
-- NUNCA REPETIR: um artigo so vira motion publicado uma vez, e cada tema so publica um por dia.
create unique index if not exists robo_motion_log_artigo_pub on public.robo_motion_log(artigo_id) where status='publicado';
create unique index if not exists robo_motion_log_dia_tema_pub on public.robo_motion_log(dia, tema) where status='publicado';
create index if not exists robo_motion_log_dia on public.robo_motion_log(dia);
alter table public.robo_motion_tema enable row level security;
alter table public.robo_motion_log enable row level security;
revoke all on public.robo_motion_tema, public.robo_motion_log from anon, authenticated;
revoke all on sequence public.robo_motion_log_id_seq from anon, authenticated;

insert into public.robo_motion_tema (tema,nome,ativo,categorias,tag_obrigatoria,canal_handle,voz,cor,ordem) values
 ('saude','Saúde',true,array['nutricao','fitoterapia','saude-mental','fitness','suplementos','doencas','saude','perigos-alimentares','biohacking-performance','epidemias','surtos','medicina-natural'],null,'@sauderedeglobal','pt-BR-Chirp3-HD-Kore','#16B39A',1),
 ('economia','Economia',true,array['economia','economia-domestica','inflacao-juros','dolar-cambio','commodities','bancos-centrais','comercio-internacional','agronegocio'],null,'@redeglobaleconomia','pt-BR-Chirp3-HD-Charon','#E2B04A',2),
 ('trabalho','Investimentos e Trabalho',true,array['mercado-de-trabalho','empreendedorismo','financas-pessoais','criptomoedas'],null,'@redeglobaltrabalho','pt-BR-Chirp3-HD-Puck','#3B82F6',3),
 ('geopolitica','Geopolítica',false,array['geopolitica'],'geo-do-dia','@jornalredeglobaldecomunicacao','pt-BR-Chirp3-HD-Fenrir','#E3202B',4)
on conflict (tema) do nothing;

-- Painel semanal de horas dos canais (mudanca 4, 21/12/2026). Escrito so pela Edge robo-motion (service role).
create table if not exists public.robo_youtube_horas (
  dia date not null,
  handle text not null,
  canal_id text,
  h365_longo numeric not null default 0,   -- horas de video longo + live nos ultimos 365 dias (estimativa do Analytics)
  h365_total numeric not null default 0,   -- todas as horas, Shorts incluidos
  h28_longo numeric not null default 0,
  views28 bigint not null default 0,
  shorts_views90 bigint not null default 0,
  inscritos bigint not null default 0,
  detalhe jsonb,
  criado_em timestamptz not null default now(),
  primary key (dia, handle)
);
alter table public.robo_youtube_horas enable row level security;
revoke all on public.robo_youtube_horas from anon, authenticated;
