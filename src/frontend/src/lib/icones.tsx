/**
 * THÉRÈSE 0.90.1 : les icônes de l'appli.
 *
 * Choix de Ludo du 06/12/2026 (TG 24728, 24768, 24769) : la DA passe en bande
 * dessinée franco-belge, ligne claire. Les objets et les notions (mail, agenda,
 * fichiers, devis...) deviennent des pictos dessinés (`public/pictos/<Nom>.png`,
 * 96 px, nommés comme l'icône lucide qu'ils remplacent) ; les signes de commande
 * (fermer, flèches, chevrons, coche, copier...) restent les icônes au trait de
 * lucide-react, lisibles à 12 ou 16 px.
 *
 * Ce module ré-exporte tout lucide-react et y remplace les noms redessinés :
 * dans le code, `import { Mail } from '../lib/icones'` (chemin relatif) donne le picto, et
 * `import { X } from '../lib/icones'` l'icône au trait. Un export nommé masque
 * celui de `export *` du même nom (règle des modules ES).
 */
import type { CSSProperties } from 'react';
import type { LucideIcon, LucideProps } from 'lucide-react';

// Ré-export voulu : ce module sert de point d'entrée unique des icônes.
// eslint-disable-next-line react-refresh/only-export-components
export * from 'lucide-react';
// Signes au trait pour l'étoile non marquée et la pastille d'état du moteur.
export { Cpu as CpuTrait, Star as StarTrait } from 'lucide-react';
// Le dessin de Bot représente un crayon. Garder l'assistant reconnaissable au trait.
export { Bot } from 'lucide-react';

function picto(nom: string): LucideIcon {
  function Picto(props: LucideProps) {
    const taille = props.size ?? 24;
    const libelle = props['aria-label'];
    const style: CSSProperties = { objectFit: 'contain', flexShrink: 0, ...props.style };
    return (
      <img
        src={`/pictos/${nom}.png`}
        width={taille}
        height={taille}
        className={props.className}
        style={style}
        alt={libelle ?? ''}
        aria-hidden={libelle ? undefined : true}
        draggable={false}
        data-picto={nom}
      />
    );
  }
  Picto.displayName = nom;
  return Picto as unknown as LucideIcon;
}

export const Mail = picto('Mail');
export const MailOpen = picto('MailOpen');
export const Inbox = picto('Inbox');
export const MessageSquare = picto('MessageSquare');
export const MessageCircle = picto('MessageCircle');
export const MessageSquarePlus = picto('MessageSquarePlus');
export const MessageSquareWarning = picto('MessageSquareWarning');
export const Phone = picto('Phone');
export const Calendar = picto('Calendar');
export const CalendarDays = picto('CalendarDays');
export const CalendarClock = picto('CalendarClock');
export const CalendarCheck = picto('CalendarCheck');
export const Clock = picto('Clock');
export const History = picto('History');
export const Bell = picto('Bell');
export const Bookmark = picto('Bookmark');
export const Megaphone = picto('Megaphone');
export const ListTodo = picto('ListTodo');
export const ListChecks = picto('ListChecks');
export const ClipboardList = picto('ClipboardList');
export const Target = picto('Target');
export const Compass = picto('Compass');
export const Flame = picto('Flame');
export const Rocket = picto('Rocket');
export const PartyPopper = picto('PartyPopper');
export const Star = picto('Star');
export const User = picto('User');
export const Users = picto('Users');
export const UserPlus = picto('UserPlus');
export const UserCheck = picto('UserCheck');
export const UserX = picto('UserX');
export const Handshake = picto('Handshake');
export const Briefcase = picto('Briefcase');
export const Headphones = picto('Headphones');
export const FileText = picto('FileText');
export const File = picto('File');
export const FileDown = picto('FileDown');
export const FileSpreadsheet = picto('FileSpreadsheet');
export const FileImage = picto('FileImage');
export const FileCode = picto('FileCode');
export const FileBarChart = picto('FileBarChart');
export const FileStack = picto('FileStack');
export const FileSignature = picto('FileSignature');
export const FileCheck = picto('FileCheck');
export const FileEdit = picto('FileEdit');
export const FilePlus2 = picto('FilePlus2');
export const FileAudio = picto('FileAudio');
export const Receipt = picto('Receipt');
export const Presentation = picto('Presentation');
export const Table = picto('Table');
export const Layers = picto('Layers');
export const Paperclip = picto('Paperclip');
export const Folder = picto('Folder');
export const FolderOpen = picto('FolderOpen');
export const FolderPlus = picto('FolderPlus');
export const FolderUp = picto('FolderUp');
export const FolderTree = picto('FolderTree');
export const FolderKanban = picto('FolderKanban');
export const FolderSync = picto('FolderSync');
export const Archive = picto('Archive');
export const Package = picto('Package');
export const Image = picto('Image');
export const ImagePlus = picto('ImagePlus');
export const ImageOff = picto('ImageOff');
export const Mic = picto('Mic');
export const MicOff = picto('MicOff');
export const Volume2 = picto('Volume2');
export const Palette = picto('Palette');
export const Keyboard = picto('Keyboard');
export const Save = picto('Save');
export const Settings = picto('Settings');
export const Wrench = picto('Wrench');
export const Plug = picto('Plug');
export const Key = picto('Key');
export const KeyRound = picto('KeyRound');
export const Calculator = picto('Calculator');
export const TestTube = picto('TestTube');
export const Terminal = picto('Terminal');
export const Accessibility = picto('Accessibility');
export const Shield = picto('Shield');
export const ShieldCheck = picto('ShieldCheck');
export const ShieldAlert = picto('ShieldAlert');
export const Database = picto('Database');
export const Server = picto('Server');
export const HardDrive = picto('HardDrive');
export const Cloud = picto('Cloud');
export const Cpu = picto('Cpu');
export const Globe = picto('Globe');
export const Sparkles = picto('Sparkles');
export const Brain = picto('Brain');
export const Lightbulb = picto('Lightbulb');
export const Wand2 = picto('Wand2');
export const Zap = picto('Zap');
export const Workflow = picto('Workflow');
export const Radar = picto('Radar');
export const Gauge = picto('Gauge');
export const Activity = picto('Activity');
export const TrendingUp = picto('TrendingUp');
export const BarChart3 = picto('BarChart3');
export const Coins = picto('Coins');
export const Wallet = picto('Wallet');
export const CreditCard = picto('CreditCard');
export const Scale = picto('Scale');
export const Gavel = picto('Gavel');
export const Home = picto('Home');
export const MapPin = picto('MapPin');
export const Search = picto('Search');
export const BookOpen = picto('BookOpen');
export const Sun = picto('Sun');
export const Moon = picto('Moon');
export const PenTool = picto('PenTool');
export const FileCode2 = picto('FileCode');
export const TestTube2 = picto('TestTube');
export const Clock3 = picto('Clock');
export const Settings2 = picto('Settings');
export const UserRound = picto('User');
export const BriefcaseBusiness = picto('Briefcase');
export const FileCheck2 = picto('FileCheck');
export const ImageIcon = picto('Image');
